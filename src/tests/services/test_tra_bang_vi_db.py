"""Trả bằng ví và hoàn ví (tài chính chặng 3c, M8 + M14).

    scripts/test-nhanh.sh src/tests/services/test_tra_bang_vi_db.py

Ví khách = tiền dư ở phần lượt / gói nơi nó sinh ra, trừ phần ``vi`` (âm đúng số đã
trả bằng ví). Luật "ví không âm" kiểm trong giao dịch, sau khoá theo khách
(``tai_chinh/vi.py``); bất biến tranh chấp nằm ở khoá advisory đó (SO-LUAT Phần 6).
KB11 chạy ba lớp bằng khung KB: trả bằng ví không phải tiền thật (dòng tiền 0),
doanh thu ghi khi làm xong, ví giảm đúng số đã dùng.
"""

from __future__ import annotations

import asyncio
from typing import Any

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.core.exceptions import SafetyGateError
from clinicai.events.catalogue import SO_NGHIA_VU
from clinicai.services.doi_hinh_thuc_service import DoiHinhThucService
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.payment_service import PaymentService
from clinicai.services.tai_chinh.doc.no_va_vi import no_va_vi
from clinicai.services.tai_chinh.ghi.xu_ly_no import hoan_vi
from clinicai.services.tai_chinh.nghia_vu import khoa_khach
from clinicai.services.tai_chinh.vi import vi_kha_dung
from tests.chay_nguoi_dua_tin import chay_ben_nhan
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_mo_phong_dong_tien_db import _lam_xong, _thu
from tests.services.test_tai_chinh_kb_dich_vu_db import (  # noqa: F401
    _bo,
    _ca,
    _chi_dinh,
    _lam_truoc_thu_sau,
    _luot,
)
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca, _check_in, _khoa
from tests.services.test_xu_ly_no_db import _quan_ly
from tests.tai_chinh_kb import THEO_LOP, Ngay, SoKB

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000


async def _tra_vi(pool: asyncpg.Pool, ca: Ca, visit: str) -> str:  # noqa: F811
    kq = await PaymentService(pool).record_payment(
        visit_id=visit,
        kind="dich_vu",
        amount=None,
        clinic_patient_id=None,
        identity=ca.thu_ngan,
        method="VI",
        idempotency_key=_khoa(),
    )
    return str(kq["payment_cycle_id"])


async def _vi(pool: asyncpg.Pool, pid: str) -> int:  # noqa: F811
    async with pool.acquire() as conn:
        return await vi_kha_dung(conn, CLINIC, pid)


async def _vi_1080(
    pool: asyncpg.Pool,  # noqa: F811
    lop: str = "nghia_vu",
    **them: int,
) -> tuple[Ca, dict[str, str], str, SoKB]:
    """Khách trả 1.080k tiền mặt cho siêu âm rồi không làm → ví 1.080k ở lượt 1.
    Trả (ca, ten → mã dịch vụ, lượt 1, sổ KB). ``them``: dịch vụ khác của ca."""
    ca, ma = await _ca(pool, sa=1080, **them)
    v1, o, so = await _luot(pool, ca, {"sa": ma["sa"]}, lop)
    await _thu(pool, ca, v1)
    await _bo(pool, ca, o["sa"])
    return ca, ma, v1, so


async def _luot_moi(
    pool: asyncpg.Pool,  # noqa: F811
    ca: Ca,
    pid: str,
    ma: str,
) -> tuple[str, str]:
    """Lượt mới của CÙNG khách với một dịch vụ. Trả (lượt, id chỉ định)."""
    v = await _check_in(pool, ca, pid, ca.loai_kham)
    return v, (await _chi_dinh(pool, ca, v, [ma]))[ma]


@THEO_LOP
async def test_kb11_dung_vi_tra_luot_sau(pool: asyncpg.Pool, lop: str) -> None:  # noqa: F811
    """Ngày 1: trả 1.080k, dịch vụ bỏ → ví 1.080k. Ngày 2: lượt mới 600k trả bằng
    ví, làm xong — không tiền thật nào vào, doanh thu 600k, ví còn 480k."""
    ca, ma, _v1, so = await _vi_1080(pool, lop, sb=600)
    await so.het_ngay(Ngay(tien=1080, vi=1080))
    v2, o2 = await _luot_moi(pool, ca, so.pid, ma["sb"])
    await _tra_vi(pool, ca, v2)
    await _lam_xong(pool, ca, o2)
    await so.het_ngay(Ngay(dt=600, vi=480))
    await so.ket_thuc()


async def test_vi_khong_du_thi_409_va_khong_ghi_gi(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, ma, _v1, so = await _vi_1080(pool, sc=1500)
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["sc"])
    with pytest.raises(ConflictError, match="Ví của khách không đủ"):
        await _tra_vi(pool, ca, v2)
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM payment_cycle WHERE visit_id = $1::uuid", v2
        )
        == 0
    )
    assert await _vi(pool, so.pid) == 1080 * K


async def test_khong_hoan_duoc_tien_da_dung_tra_luot_khac(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Ví 1.080k sinh ở lượt 1; 600k đã trả lượt 2. Hoàn trọn 1.080k của lượt 1 thì
    ví âm → 409; quản lý chỉ hoàn được 480k còn lại."""
    ca, ma, v1, so = await _vi_1080(pool, sb=600)
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["sb"])
    await _tra_vi(pool, ca, v2)
    with pytest.raises(ConflictError, match="ví của khách sẽ âm 600.000đ"):
        await HoanTienService(pool).hoan_tien_thua(
            identity=ca.thu_ngan, visit_id=v1, method="CASH"
        )
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM payment_refund WHERE visit_id = $1::uuid", v1
        )
        == 0
    )
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    ql = await _quan_ly(pool, ca)
    dong = [d for d in (await no_va_vi(pool, ql))["vi"] if d["khach_id"] == so.pid]
    assert [(d["visit_id"], d["so_tien"], d["vi_khach"]) for d in dong] == [
        (v1, 1080 * K, 480 * K)
    ]
    assert (dong[0]["co_the_hoan"], dong[0]["hoan_toi_da"]) == (True, 480 * K)
    assert dong[0]["con_lai"] == 480 * K  # số màn hiện, không phải 1.080k lúc đầu
    assert "ví còn 480.000đ" in str(dong[0]["ly_do_khong"])
    # Khách xin nốt phần còn lại: hoàn đúng 480k, quá một đồng thì chặn.
    kw: dict[str, Any] = {"visit_id": v1, "ly_do": "Khách xin nốt", "method": "CASH"}
    with pytest.raises(ConflictError, match="ví của khách sẽ âm"):
        await hoan_vi(pool, ql, so_tien=480 * K + 1, **kw)
    assert (await hoan_vi(pool, ql, so_tien=480 * K, **kw))["so_tien"] == 480 * K
    assert await _vi(pool, so.pid) == 0
    # Ví về 0: khách rời danh sách, dù phần gốc của lượt 1 vẫn còn 600k chưa đối trừ.
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    con = [d for d in (await no_va_vi(pool, ql))["vi"] if d["khach_id"] == so.pid]
    assert con == []


async def test_huy_phieu_tra_bang_vi_tra_lai_vi(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, ma, _v1, so = await _vi_1080(pool, sb=600)
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["sb"])
    cid = await _tra_vi(pool, ca, v2)
    assert await _vi(pool, so.pid) == 480 * K
    await PaymentService(pool).void_payment(
        payment_cycle_id=cid,
        visit_id=v2,
        kind="dich_vu",
        reason="Thu nhầm, huỷ phiếu",
        identity=ca.thu_ngan,
    )
    assert await _vi(pool, so.pid) == 1080 * K


async def test_phieu_tra_bang_vi_khong_doi_hinh_thuc(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, ma, _v1, so = await _vi_1080(pool, sb=600)
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["sb"])
    cid = await _tra_vi(pool, ca, v2)
    with pytest.raises(ConflictError):
        await DoiHinhThucService(pool).doi(
            identity=ca.thu_ngan,
            payment_cycle_id=cid,
            hinh_thuc="CASH",
            ly_do="Khách đưa tiền mặt",
        )
    assert (
        await pool.fetchval(
            "SELECT method FROM payment_cycle WHERE payment_cycle_id = $1::uuid", cid
        )
        == "VI"
    )


async def test_hai_lan_tra_vi_chen_nhau_chi_mot_lan_qua(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Ví 1.080k, hai lượt 600k cùng trả bằng ví một lúc. Giữ khoá của khách để cả
    hai lệnh đã ghi lần thu và cùng đợi ở bước kiểm ví; nhả ra thì lệnh nào tới sau
    thấy lệnh trước → 409. Không bao giờ hai lệnh cùng qua (ví âm)."""
    ca, ma, _v1, so = await _vi_1080(pool, sb=600)
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["sb"])
    v3, _ = await _luot_moi(pool, ca, so.pid, ma["sb"])
    giu = await pool.acquire()
    try:
        tr = giu.transaction()
        await tr.start()
        await khoa_khach(giu, CLINIC, so.pid)
        lenh = [asyncio.create_task(_tra_vi(pool, ca, v)) for v in (v2, v3)]
        dang_doi = 0
        for _ in range(200):
            dang_doi = await pool.fetchval(
                "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory'"
                " AND NOT granted"
            )
            if dang_doi >= 2:
                break
            await asyncio.sleep(0.05)
        assert dang_doi >= 2, "hai lệnh chưa cùng đợi khoá của khách"
        await tr.commit()
    finally:
        await pool.release(giu)
    kq = await asyncio.gather(*lenh, return_exceptions=True)
    assert sum(isinstance(k, str) for k in kq) == 1
    assert sum(isinstance(k, ConflictError) for k in kq) == 1
    assert await _vi(pool, so.pid) == 480 * K


async def test_quan_ly_hoan_vi_cua_luot(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, _ma, v1, so = await _vi_1080(pool)
    with pytest.raises(SafetyGateError):
        await hoan_vi(pool, ca.thu_ngan, visit_id=v1, ly_do="Khách xin lại tiền")
    ql = await _quan_ly(pool, ca)
    kq = await hoan_vi(pool, ql, visit_id=v1, ly_do="Khách xin lại tiền", method="CASH")
    assert kq["so_tien"] == 1080 * K
    assert await _vi(pool, so.pid) == 0
    with pytest.raises(ConflictError, match="không còn tiền để hoàn"):
        await hoan_vi(pool, ql, visit_id=v1, ly_do="Bấm lại lần hai")
