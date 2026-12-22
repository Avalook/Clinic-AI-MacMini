"""Bỏ món đã trả khi lượt còn thiếu tiền: bù nợ của lượt trước, dư mới vào ví.

    scripts/test-nhanh.sh src/tests/services/test_bu_no_cung_luot_db.py

Tuyền chốt 22/12/2026. Mỗi ca ghim ĐÚNG số ví và số nợ sau từng bước, kể cả khi
hoàn tác. Cuối tệp: "Hoàn tiền thừa" của phiếu ngày cũ chỉ Quản lý bấm được.
"""

# ruff: noqa: F811 — fixture pool / kb được import từ bộ test đang có.

from __future__ import annotations

from typing import Any

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.core.exceptions import SafetyGateError
from clinicai.services.hoan_tac_service import HoanTacService, tien_thua_cua_luot
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.payment_service import PaymentService
from clinicai.services.phi_kham_service import PhiKhamService
from clinicai.services.so_sua_chi_dinh_service import SoSuaChiDinhService
from clinicai.services.tai_chinh.ghi.hoan_phieu_cu import gan_ly_do_hoan
from clinicai.services.tai_chinh.ghi.xu_ly_no import xoa_no
from clinicai.services.tien_thua_service import DAU_BU_NO, tien_thua_khi_ve
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_giam_gia_khong_lam_db import G45, _vi
from tests.services.test_mo_phong_dong_tien_db import _lam_xong
from tests.services.test_tai_chinh_bao_cao_db import lam_truoc  # noqa: F401
from tests.services.test_tai_chinh_kb_dich_vu_db import (
    _ca,
    _chi_dinh,
    _luot,
    _xac_minh,
)
from tests.services.test_thu_dich_vu_nhieu_lan_db import _phi_kham_con
from tests.services.test_thu_mot_phan_db import _con_no, _huy, _tra
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca, _khoa
from tests.services.test_tien_thuoc_cp1_db import tao_quay
from tests.services.test_tra_bang_vi_db import _luot_moi
from tests.services.test_xu_ly_no_db import _quan_ly
from tests.tai_chinh_kb import THEO_LOP, Ngay, SoKB

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000


async def _dung(
    pool: asyncpg.Pool, thu_tu: str, lop: str = "nghia_vu", **gia: int
) -> tuple[Ca, dict[str, str], str, dict[str, str], SoKB]:
    """Một lượt có các món ``gia``; ``thu_tu`` = món đứng trước được trả trước (phần
    trả thiếu rơi vào món cuối)."""
    ca, ma = await _ca(pool, **gia)
    v, o, so = await _luot(pool, ca, ma, lop)
    for i, mon in enumerate(thu_tu):
        await pool.execute(
            "UPDATE service_order SET created_at = now() - interval '1 hour'"
            " + make_interval(secs => $2) WHERE id = $1::uuid",
            o[mon],
            float(i),
        )
    return ca, ma, v, o, so


async def _bo(pool: asyncpg.Pool, ca: Ca, order: str) -> dict[str, Any]:
    return await HoanTacService(pool).huy_chi_dinh(
        order_id=order, identity=ca.bac_si, xac_nhan=True, ly_do="Khách không làm"
    )


async def _dat_lai(pool: asyncpg.Pool, ca: Ca, bo: dict[str, Any]) -> None:
    await SoSuaChiDinhService(pool).hoan_tac(
        so_id=bo["so_sua_id"], identity=ca.bac_si, ly_do="Bấm nhầm"
    )


async def _so(pool: asyncpg.Pool, v: str) -> tuple[int, int]:
    """(ví, còn nợ)."""
    return await _vi(pool, v), await _con_no(pool, v)


async def _lan_bu(pool: asyncpg.Pool, v: str, status: str = "PAID") -> list[str]:
    rows = await pool.fetch(
        "SELECT payment_cycle_id::text AS id FROM payment_cycle"
        " WHERE visit_id = $1::uuid AND bill_revision = $2 AND status = $3",
        v,
        DAU_BU_NO,
        status,
    )
    return [r["id"] for r in rows]


@pytest.mark.parametrize(("thu_tu", "bu"), [("ab", 0), ("ba", 180 * K)])
async def test_bo_mot_mon_con_no_dung_25k_o_ca_hai_thu_tu(
    pool: asyncpg.Pool, thu_tu: str, bu: int
) -> None:
    """450k giảm 45k, trả 200k, bỏ b: còn a 225k → nợ 25k, ví 0, bất kể phần thiếu
    trước đó nằm ở món nào. Đặt lại b thì về đúng nợ 205k."""
    ca, _ma, v, o, _ = await _dung(pool, thu_tu, a=250, b=200)
    await _tra(pool, ca, v, 200, **G45)
    kq = await _bo(pool, ca, o["b"])
    assert (kq["bu_no"], kq["tien_thua"]) == (bu, 0)
    assert await _so(pool, v) == (0, 25 * K)
    async with pool.acquire() as conn:
        assert await tien_thua_cua_luot(conn, CLINIC, [v]) == {}
    await _dat_lai(pool, ca, kq)
    assert await _so(pool, v) == (0, 205 * K)
    assert await _lan_bu(pool, v) == []


async def test_bo_hai_mon_roi_dat_lai_tung_mon(pool: asyncpg.Pool) -> None:
    ca, _ma, v, o, _ = await _dung(pool, "bca", a=250, b=200, c=100)
    await _tra(pool, ca, v, 300)
    b = await _bo(pool, ca, o["b"])
    assert await _so(pool, v) == (0, 50 * K)
    c = await _bo(pool, ca, o["c"])
    assert (c["bu_no"], c["tien_thua"]) == (50 * K, 50 * K)
    assert await _so(pool, v) == (50 * K, 0)
    # Quầy và hộp check-out chỉ mời hoàn 50k, không phải 300k.
    async with pool.acquire() as conn:
        quay = await tien_thua_cua_luot(conn, CLINIC, [v])
        ve = await tien_thua_khi_ve(conn, CLINIC, v)
    assert quay[v]["tong"] == 50 * K
    assert ve is not None and ve["tong"] == 50 * K
    await _dat_lai(pool, ca, c)
    assert await _so(pool, v) == (0, 50 * K)
    await _dat_lai(pool, ca, b)
    assert await _so(pool, v) == (0, 250 * K)


async def test_chi_hoan_duoc_phan_con_lai(pool: asyncpg.Pool) -> None:
    ca, _ma, v, o, _ = await _dung(pool, "ba", a=150, b=200)
    await _tra(pool, ca, v, 250)  # b đủ 200, a trả 50 còn thiếu 100
    await _bo(pool, ca, o["b"])
    assert await _so(pool, v) == (100 * K, 0)
    svc = HoanTienService(pool)
    kq = await svc.hoan_tien_thua(identity=ca.thu_ngan, visit_id=v)
    assert (kq["amount"], kq["theo_hinh_thuc"]) == (100 * K, {"CASH": 100 * K})
    assert await _so(pool, v) == (0, 0)
    assert (await svc.hoan_tien_thua(identity=ca.thu_ngan, visit_id=v))["already"]


async def test_bo_not_mon_da_bu_thi_tra_lai_du_tien_mat(pool: asyncpg.Pool) -> None:
    ca, _ma, v, o, _ = await _dung(pool, "ba", a=250, b=200)
    await _tra(pool, ca, v, 200)
    await _bo(pool, ca, o["b"])
    await _bo(pool, ca, o["a"])
    assert await _so(pool, v) == (200 * K, 0)
    kq = await HoanTienService(pool).hoan_tien_thua(identity=ca.thu_ngan, visit_id=v)
    assert (kq["amount"], kq["theo_hinh_thuc"]) == (200 * K, {"CASH": 200 * K})
    assert await _so(pool, v) == (0, 0)


async def test_da_tra_not_thi_phai_huy_lan_tra_not_truoc(pool: asyncpg.Pool) -> None:
    """Bù 200k rồi khách trả nốt 50k: đặt lại b sẽ kéo 200k đi → 409, không ghi gì.
    Huỷ lần trả nốt rồi thì đặt lại được."""
    ca, _ma, v, o, _ = await _dung(pool, "ba", a=250, b=200)
    await _tra(pool, ca, v, 200)
    bo = await _bo(pool, ca, o["b"])
    cuoi = await _tra(pool, ca, v)
    assert await _so(pool, v) == (0, 0)
    with pytest.raises(ConflictError):
        await _dat_lai(pool, ca, bo)
    assert await _so(pool, v) == (0, 0) and len(await _lan_bu(pool, v)) == 1
    await _huy(pool, ca, v, cuoi)
    await _dat_lai(pool, ca, bo)
    assert await _so(pool, v) == (0, 250 * K)


async def test_huy_phieu_goc(pool: asyncpg.Pool) -> None:
    """Huỷ lần bù trước thì được, và máy không tự bù lại; rồi huỷ được phiếu gốc."""
    ca, _ma, v, o, _ = await _dung(pool, "ba", a=250, b=200)
    goc = await _tra(pool, ca, v, 200)
    await _bo(pool, ca, o["b"])
    with pytest.raises(ConflictError):
        await _huy(pool, ca, v, goc)
    [bu] = await _lan_bu(pool, v)
    await _huy(pool, ca, v, bu)
    assert await _so(pool, v) == (200 * K, 250 * K)
    await _huy(pool, ca, v, goc)
    assert await _so(pool, v) == (0, 250 * K)


async def test_chuyen_khoan_ve_roi_moi_bu(pool: asyncpg.Pool) -> None:
    ca, _ma, v, o, _ = await _dung(pool, "ba", a=250, b=200)
    cid = await _tra(pool, ca, v, 200, method="TRANSFER")
    kq = await _bo(pool, ca, o["b"])
    assert kq["bu_no"] == 0 and await _lan_bu(pool, v) == []
    await _xac_minh(pool, ca, v, cid)
    assert await _so(pool, v) == (0, 50 * K)


async def test_no_da_xoa_thi_khong_bu(pool: asyncpg.Pool, lam_truoc: None) -> None:
    ca, _ma, v, o, _ = await _dung(pool, "ba", a=250, b=200)
    await _tra(pool, ca, v, 200)
    await _lam_xong(pool, ca, o["a"])
    await xoa_no(pool, await _quan_ly(pool, ca), visit_id=v, ly_do="Khách khó khăn")
    kq = await _bo(pool, ca, o["b"])
    assert (kq["bu_no"], kq["tien_thua"]) == (0, 200 * K)
    assert await _so(pool, v) == (200 * K, 0)


async def test_vi_da_tieu_o_luot_khac_thi_chi_bu_phan_con(pool: asyncpg.Pool) -> None:
    """Ví 200k của lượt 1, lượt 2 dùng 150k. Lượt 1 thêm món 100k trả 40k: chỉ bù
    được 50k còn trong ví, nợ còn 10k."""
    ca, ma = await _ca(pool, b=200, x=150, c=100)
    v1, o, so = await _luot(pool, ca, {"b": ma["b"]}, "nghia_vu")
    await _tra(pool, ca, v1)
    await _bo(pool, ca, o["b"])
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["x"])
    await _tra(pool, ca, v2, method="VI")
    await _chi_dinh(pool, ca, v1, [ma["c"]])
    await _tra(pool, ca, v1, 40)
    assert await _so(pool, v1) == (0, 10 * K)


async def test_bo_tick_dich_vu_kham(pool: asyncpg.Pool) -> None:
    """Khám 300k + 200k, trả 300k, bỏ tick món 300k: ví 100k, hết nợ. Tick lại: nợ
    200k như cũ."""
    kb = await tao_quay(pool)
    a = await _phi_kham_con(kb, f"Khám A {kb.duoi}", 300_000)
    b = await _phi_kham_con(kb, f"Khám B {kb.duoi}", 200_000)
    svc = PhiKhamService(kb.pool)
    await svc.chon(visit_id=kb.visit_id, ids=[a, b], identity=kb.bac_si)
    assert await _con_no(kb.pool, kb.visit_id) == 500 * K
    await PaymentService(kb.pool).record_payment(
        visit_id=kb.visit_id,
        kind="dich_vu",
        amount=None,
        clinic_patient_id=None,
        identity=kb.thu_ngan,
        method="CASH",
        idempotency_key=_khoa(),
        thuc_thu=300 * K,
    )
    await svc.chon(visit_id=kb.visit_id, ids=[b], identity=kb.bac_si)
    assert await _so(kb.pool, kb.visit_id) == (100 * K, 0)
    await svc.chon(visit_id=kb.visit_id, ids=[a, b], identity=kb.bac_si)
    assert await _so(kb.pool, kb.visit_id) == (0, 200 * K)


@THEO_LOP
async def test_ba_so_van_can(pool: asyncpg.Pool, lop: str, lam_truoc: None) -> None:
    """Làm xong a 250k, trả 200k, bỏ b → nợ 50k, không tiền thật nào thêm; hôm sau
    trả 50k: hết nợ, doanh thu không ghi lần hai."""
    ca, _ma, v, o, so = await _dung(pool, "ba", lop, a=250, b=200)
    await _tra(pool, ca, v, 200)
    await _lam_xong(pool, ca, o["a"])
    await _bo(pool, ca, o["b"])
    await so.het_ngay(Ngay(tien=200, dt=250, no=50))
    await _tra(pool, ca, v)
    await so.het_ngay(Ngay(tien=50))
    await so.ket_thuc()


@pytest.mark.parametrize(
    ("quan_ly", "phieu_cu", "duoc"),
    [
        (True, True, True),
        (True, False, True),
        (False, True, False),
        (False, False, True),
    ],
)
async def test_hoan_tien_thua_phieu_cu_chi_quan_ly(
    pool: asyncpg.Pool, quan_ly: bool, phieu_cu: bool, duoc: bool
) -> None:
    ca, _ma, v, o, _ = await _dung(pool, "ab", a=250, b=200)
    await _tra(pool, ca, v)
    kq = await _bo(pool, ca, o["b"])
    assert kq["ly_do_khong_hoan"] is None
    if phieu_cu:
        # DB cấm sửa giờ phiếu đã thu; tắt trigger trong giao dịch này để dựng.
        async with pool.acquire() as conn, conn.transaction():
            await conn.execute("SET LOCAL session_replication_role = replica")
            await conn.execute(
                "UPDATE payment_cycle SET paid_at = paid_at - interval '1 day',"
                " created_at = created_at - interval '1 day'"
                " WHERE visit_id = $1::uuid",
                v,
            )
    ai = await _quan_ly(pool, ca) if quan_ly else ca.thu_ngan
    svc = HoanTienService(pool)
    # Quầy và hộp check-out: có câu thay nút đúng khi máy chủ sẽ chặn.
    async with pool.acquire() as conn:
        khoi = [
            (await tien_thua_cua_luot(conn, CLINIC, [v]))[v],
            await tien_thua_khi_ve(conn, CLINIC, v),
        ]
    for k in khoi:
        man = gan_ly_do_hoan(ai, k)
        assert man is not None and (man["ly_do_khong_hoan"] is None) is duoc
    if duoc:
        assert (await svc.hoan_tien_thua(identity=ai, visit_id=v))["amount"] == 200 * K
        return
    with pytest.raises(SafetyGateError, match="chỉ Quản lý"):
        await svc.hoan_tien_thua(identity=ai, visit_id=v)
    assert await _vi(pool, v) == 200 * K
