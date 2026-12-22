"""Khung "Sổ tiền của khách": phiếu theo lượt và lịch sử khớp số dư của sổ nghĩa vụ.

scripts/test-nhanh.sh src/tests/services/test_so_khach_db.py
"""

from __future__ import annotations

import uuid
from typing import Any

import asyncpg
import pytest

from clinicai.api.exceptions import NotFoundError
from clinicai.api.v1.routers.tai_chinh_so_khach import SoKhachRa
from clinicai.core.exceptions import SafetyGateError
from clinicai.events.catalogue import SO_NGHIA_VU
from clinicai.services.payment_service import PaymentService
from clinicai.services.tai_chinh.doc.so_khach import so_tien_cua_khach
from tests.chay_nguoi_dua_tin import chay_ben_nhan
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_mo_phong_dong_tien_db import _lam_xong, _thu
from tests.services.test_tai_chinh_kb_dich_vu_db import (  # noqa: F401
    _ca,
    _lam_truoc_thu_sau,
    _luot,
)
from tests.services.test_tra_bang_vi_db import _luot_moi, _tra_vi, _vi_1080
from tests.services.test_xu_ly_no_db import _no_500, _quan_ly

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000


async def _doc(pool: asyncpg.Pool, ql: Any, khach: str) -> dict[str, Any]:  # noqa: F811
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    so = await so_tien_cua_khach(pool, ql, khach=khach)
    return SoKhachRa.model_validate(so).model_dump()


def _co_tien(p: dict[str, Any]) -> list[dict[str, Any]]:
    """Bỏ dòng phí khám 0đ của ca thử."""
    return [d for d in p["dong"] if d["gia"]]


def _khop(so: dict[str, Any]) -> None:
    """Bất biến của khung: lịch sử nối nhau và dừng đúng ở bốn số hiện tại; tổng
    phiếu = tổng các dòng, tiền vào = tiền các lần trả còn hiệu lực."""
    truoc = dict.fromkeys(so["so_du"], 0)
    for b in reversed(so["bien_dong"]):
        truoc = {k: truoc[k] + b["chenh"][k] for k in truoc}
        assert b["sau"] == truoc
    assert truoc == so["so_du"]
    for p in so["phieu"]:
        con_hieu_luc = [x["so_tien"] for x in p["lan_tra"] if not x["da_huy"]]
        assert p["da_tra"] == sum(con_hieu_luc)
        assert p["phai_tra"] == sum(d["phai_tra"] for d in p["dong"])


async def test_tien_vao_vi_roi_dung_vi_nhin_ra_tu_dau_toi_dau(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    """Lượt 1 trả 1.080k rồi không làm → ví. Lượt 2 dịch vụ 600k trả bằng ví, làm
    xong → ví còn 480k."""
    ca, ma, v1, kb = await _vi_1080(pool, sb=600)
    await chay_ben_nhan(pool, SO_NGHIA_VU)  # sổ ghi theo từng việc, như worker thật
    v2, o2 = await _luot_moi(pool, ca, kb.pid, ma["sb"])
    await _tra_vi(pool, ca, v2)
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    await _lam_xong(pool, ca, o2)
    so = await _doc(pool, await _quan_ly(pool, ca), kb.pid)

    _khop(so)
    assert so["so_du"] == {"vi": 480 * K, "nhan_truoc": 0, "cho_hoan": 0, "khach_no": 0}
    p2, p1 = so["phieu"]
    assert (p1["visit_id"], p1["phai_tra"], p1["da_tra"], p1["vao_vi"]) == (
        v1,
        0,
        1080 * K,
        1080 * K,
    )
    assert [d["trang_thai"] for d in _co_tien(p1)] == ["Không làm"]
    assert (p2["visit_id"], p2["phai_tra"], p2["da_tra"], p2["con_thieu"]) == (
        v2,
        600 * K,
        600 * K,
        0,
    )
    assert [(d["gia"], d["da_xong"]) for d in _co_tien(p2)] == [(600 * K, True)]
    assert [(x["hinh_thuc"], x["trang_thai"]) for x in p2["lan_tra"]] == [
        ("Ví", "Đã nhận")
    ]
    vi = [b for b in so["bien_dong"] if b["chenh"]["vi"]]
    assert [(b["chenh"]["vi"], b["visit_id"]) for b in vi] == [
        (-600 * K, v2),
        (1080 * K, v1),
    ]
    assert vi[0]["giai_thich"].startswith("Lấy tiền ví trả cho lượt khám ngày")
    assert vi[1]["giai_thich"].endswith("vào ví")


async def test_so_ghi_tre_thi_khong_ke_sai_luot(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Mọi sự kiện tới sổ sau khi đã trả bằng ví: chênh lệch ví rơi vào sự kiện của
    lượt 1. Không được nói tiền ví trả cho lượt 1."""
    ca, ma, v1, kb = await _vi_1080(pool, sb=600)
    v2, _ = await _luot_moi(pool, ca, kb.pid, ma["sb"])
    await _tra_vi(pool, ca, v2)
    so = await _doc(pool, await _quan_ly(pool, ca), kb.pid)
    _khop(so)
    (dung,) = [b for b in so["bien_dong"] if b["chenh"]["vi"] < 0]
    assert dung["visit_id"] != v1
    assert dung["visit_id"] == v2 or "phiếu" in dung["giai_thich"]


async def test_da_lam_chua_tra_va_phieu_huy(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Làm xong 500k, thu rồi huỷ phiếu: phiếu còn thiếu 500k = số nợ, lần thu đã
    huỷ vẫn thấy mà không tính vào đã trả."""
    ca, v, kb = await _no_500(pool)
    await _thu(pool, ca, v)
    cid = await pool.fetchval(
        "SELECT payment_cycle_id::text FROM payment_cycle WHERE visit_id = $1::uuid", v
    )
    await PaymentService(pool).void_payment(
        payment_cycle_id=cid,
        visit_id=v,
        kind="dich_vu",
        reason="Thu nhầm, huỷ phiếu",
        identity=ca.thu_ngan,
    )
    so = await _doc(pool, await _quan_ly(pool, ca), kb.pid)
    _khop(so)
    (p,) = so["phieu"]
    assert (p["phai_tra"], p["da_tra"], p["con_thieu"]) == (500 * K, 0, 500 * K)
    assert so["so_du"]["khach_no"] == 500 * K
    assert [x["trang_thai"] for x in p["lan_tra"]] == ["Đã huỷ"]


async def test_thu_mot_phan_van_mot_dong(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Trả 200k trên 500k rồi trả nốt: một dịch vụ, một dòng, hai lần trả."""
    ca, v, kb = await _no_500(pool)
    ql = await _quan_ly(pool, ca)
    await _tra(pool, ca, v, 200 * K)
    so = await _doc(pool, ql, kb.pid)
    _khop(so)
    (d,) = _co_tien(so["phieu"][0])
    assert (d["gia"], d["da_tra"], d["con_thieu"]) == (500 * K, 200 * K, 300 * K)
    assert so["so_du"]["khach_no"] == 300 * K
    await _tra(pool, ca, v, None)
    so = await _doc(pool, ql, kb.pid)
    _khop(so)
    (d,) = _co_tien(so["phieu"][0])
    assert (d["gia"], d["da_tra"], d["con_thieu"]) == (500 * K, 500 * K, 0)
    assert "trả nốt" not in d["ten"]
    assert len(so["phieu"][0]["lan_tra"]) == 2


async def _tra(pool: asyncpg.Pool, ca: Any, v: str, thuc_thu: int | None) -> None:  # noqa: F811
    await PaymentService(pool).record_payment(
        visit_id=v,
        kind="dich_vu",
        amount=None,
        clinic_patient_id=None,
        identity=ca.thu_ngan,
        method="CASH",
        idempotency_key=uuid.uuid4().hex,
        thuc_thu=thuc_thu,
    )


async def test_ma_rac_khach_la_va_khong_quyen(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, _v, kb = await _no_500(pool)
    ql = await _quan_ly(pool, ca)
    for rac in ("rac", "", "1' OR 1=1", str(uuid.uuid4())):
        with pytest.raises(NotFoundError):
            await so_tien_cua_khach(pool, ql, khach=rac)
    with pytest.raises(SafetyGateError):
        await so_tien_cua_khach(pool, ca.thu_ngan, khach=kb.pid)
