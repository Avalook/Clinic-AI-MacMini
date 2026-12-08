"""Kê thuốc hết hàng · quầy không thu dòng hết · In đơn chưa thu · Huỷ đơn chờ thu ·
thu ở Cấp thuốc (Tuyền 03/12/2026, `docs/KE-HOACH-DON-THUOC-LIEU-NGAY.md` việc 1 + 3).

    scripts/test-nhanh.sh src/tests/services/test_ke_het_hang_thu_in_huy_db.py
"""

# ruff: noqa: F811 — fixture `q` được IMPORT từ CP1.

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.services import ban_theo_don_service as btd
from clinicai.services import khach_khong_lay as kkl
from clinicai.services.ban_le_service import BanLeService
from clinicai.services.cashier_board_service import CashierBoardService
from clinicai.services.pharmacy_service import PharmacyService
from clinicai.services.phieu_kham_service import PhieuKhamService, kiem_quyen_core
from clinicai.services.quay_thuoc_service import QuayThuocService
from clinicai.services.thuoc.don_chua_thu import don_chua_thu
from clinicai.services.thuoc.hoa_don_thuoc import CAU_HET_HANG
from tests.services.test_ke_don_het_lo_db import (
    _dong_don,
    _luu,
    _thuoc_het,
    _vat_tu_trung_ma,
)
from tests.services.test_tien_thuoc_cp1_db import (
    Quay,
    _don,
    _hd,
    _thuoc,
    q,  # noqa: F401
)
from tests.services.test_tien_thuoc_cp3_db import _thu

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _mac_dinh_prod(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0")
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "1")


async def _ke_het_va_con(q: Quay, ton: int = 50) -> tuple[str, str]:
    """Bác sĩ kê hai thuốc: một hết cả quầy + kho, một còn `ton` viên ở quầy.
    Trả (id dòng thuốc hết, id dòng thuốc còn)."""
    het = await _thuoc_het(q, f"Hết sạch {q.duoi}")
    con = await _thuoc(q, ten=f"Còn hàng {q.duoi}", ton=ton)
    await _luu(
        q,
        [
            {"drug_catalog_id": het, "drug_name": "Hết sạch", "quantity": "2 viên"},
            {"drug_catalog_id": con, "drug_name": "Còn hàng", "quantity": "3 viên"},
        ],
    )
    a, b = await _dong_don(q)
    return (a["id"], b["id"]) if a["drug_catalog_id"] == het else (b["id"], a["id"])


async def _mua(q: Quay, rx: str) -> object:
    return await q.pool.fetchval(
        "SELECT purchased_qty FROM prescription WHERE id = $1::uuid", rx
    )


# ── Việc 1: ô chọn kê đơn ────────────────────────────────────────────────────
async def test_o_chon_ke_don_gan_co_het_ca_kho_quay_vat_tu_mien(q: Quay) -> None:
    het = await _thuoc_het(q, f"Hết ô chọn {q.duoi}")
    con = await _thuoc(q, ten=f"Còn ô chọn {q.duoi}", ton=5)
    rong = await _thuoc(q, ten=f"Chỉ danh mục {q.duoi}")  # chưa từng nhập lô
    vt = await _vat_tu_trung_ma(q)
    svc = PhieuKhamService(q.pool, kiem_quyen=kiem_quyen_core)
    mau = (await svc.tham_chieu_that(identity=q.bac_si))["mau_thuoc"]
    co = {m["drug_catalog_id"]: m["het_ca_kho_quay"] for m in mau}
    assert co[het] is True, "thuốc hết vẫn có trong ô chọn, mang cờ cảnh báo"
    assert co[con] is False
    assert co[vt] is False, "vật tư trùng mã miễn (tồn âm được phép)"
    # Tuyền 03/12: bàn khám = thuốc ở kho / quầy (lô về 0 vẫn tính), không cả danh mục.
    o = {m["drug_catalog_id"]: m["co_o_kho_quay"] for m in mau}
    assert (o[het], o[con], o.get(rong, False)) == (True, True, False)


# ── Việc 1: thu ngân thuốc ───────────────────────────────────────────────────
async def test_hoa_don_dong_het_hang_co_co_het_hang_dong_chi_con_thi_khong(
    q: Quay,
) -> None:
    het_rx, _ = await _ke_het_va_con(q, ton=1)  # còn 1 viên mà kê 3 → "Chỉ còn"
    hd = await _hd(q, "thuoc")
    co = {d.source_id: (d.het_hang, d.sua_so_mo_khoa) for d in hd.dong_khoa}
    assert co[het_rx] == (True, False)
    assert [v for k, v in co.items() if k != het_rx] == [(False, True)]


async def test_tich_lai_dong_het_hang_bi_tu_choi_409_khong_ghi(q: Quay) -> None:
    het_rx, con_rx = await _ke_het_va_con(q)
    quay = QuayThuocService(q.pool)
    await quay.chon(prescription_id=het_rx, mua=False, identity=q.thu_ngan)
    with pytest.raises(ConflictError, match="Thuốc đã hết hàng"):
        await quay.chon(prescription_id=het_rx, mua=True, identity=q.thu_ngan)
    assert await _mua(q, het_rx) == Decimal(0), "giao dịch lùi — dòng vẫn bỏ tick"
    # Dòng còn hàng: bỏ rồi tích lại bình thường.
    await quay.chon(prescription_id=con_rx, mua=False, identity=q.thu_ngan)
    await quay.chon(prescription_id=con_rx, mua=True, identity=q.thu_ngan)
    assert await _mua(q, con_rx) is None
    assert CAU_HET_HANG.startswith("Thuốc đã hết hàng")


async def test_dong_het_hang_khong_chan_thu_dong_con(q: Quay) -> None:
    await _ke_het_va_con(q)
    assert (await _hd(q, "thuoc")).tong == 15_000  # 3 viên × 5.000, dòng hết 0đ
    assert (await _thu(q))["status"] == "PAID"


# ── Việc 1: "Bán theo đơn này" ───────────────────────────────────────────────
async def test_ban_theo_don_bo_qua_thuoc_het_khong_hong_ca_lan_noi(q: Quay) -> None:
    het = await _thuoc(q, ten=f"Đơn hết {q.duoi}")
    con = await _thuoc(q, ten=f"Đơn còn {q.duoi}", ton=100)
    for drug in (het, con):
        rx = await _don(q, so=4, ten=f"go {uuid.uuid4().hex[:4]}")
        await PharmacyService(q.pool).xac_dinh_thuoc(
            identity=q.duoc_si, prescription_id=rx, drug_catalog_id=drug
        )
    pid = await q.pool.fetchval(
        "SELECT clinic_patient_id::text FROM visit WHERE visit_id = $1::uuid",
        q.visit_id,
    )
    vid = (
        await BanLeService(q.pool).mo_luot(identity=q.thu_ngan, clinic_patient_id=pid)
    )["visit_id"]
    kq = await btd.noi_don(
        q.pool, q.thu_ngan, visit_id=vid, don_goc_visit_id=q.visit_id
    )
    assert kq["so_dong_them"] == 1
    assert [c for c in kq["bo_qua"] if "đã hết hàng" in c] == [
        "“Đơn hết " + q.duoi + "”: đã hết hàng ở quầy và kho — không thêm."
    ]
    them = await q.pool.fetch(
        "SELECT drug_catalog_id::text AS t FROM prescription WHERE visit_id = $1::uuid"
        " AND removed_at IS NULL",
        vid,
    )
    assert [r["t"] for r in them] == [con]


# ── Việc 3: Huỷ đơn chờ thu ──────────────────────────────────────────────────
async def _o_hang_cho(q: Quay) -> bool:
    bang = await CashierBoardService(q.pool).board(identity=q.thu_ngan, modes=["thuoc"])
    return any(i["visit_id"] == q.visit_id for i in bang["items"])


async def test_huy_don_cho_thu_roi_hang_cho_mo_lai_thi_quay_ve(q: Quay) -> None:
    await _ke_het_va_con(q)
    assert await _o_hang_cho(q)
    kq = await kkl.khong_lay_ca_don(q.pool, q.thu_ngan, q.visit_id, "Khách đổi ý")
    assert kq["so_dong"] == 2
    assert not await _o_hang_cho(q), "huỷ xong lượt rời hàng chờ thu thuốc"
    lai = await kkl.mo_lai_ca_don(q.pool, q.thu_ngan, q.visit_id)
    assert lai["so_dong"] == 2
    assert await _o_hang_cho(q), "mở lại → lượt về hàng chờ"


async def test_huy_mot_phan_luot_van_o_hang_cho(q: Quay) -> None:
    het_rx, _ = await _ke_het_va_con(q)
    await PharmacyService(q.pool).tu_choi(
        identity=q.duoc_si, prescription_id=het_rx, ly_do="Mua nơi khác"
    )
    assert await _o_hang_cho(q), "còn dòng chưa huỷ thì lượt vẫn chờ thu"


# ── Việc 3: In đơn chưa thu ──────────────────────────────────────────────────
async def test_in_don_chua_thu_dung_hoa_don_quay_dong_het_khong_gia(q: Quay) -> None:
    het_rx, _ = await _ke_het_va_con(q)
    p = await don_chua_thu(q.pool, q.thu_ngan, q.visit_id)
    assert p["chua_thu"] is True
    assert p["tong"] == (await _hd(q, "thuoc")).tong == 15_000
    assert p["khach"] == "BN thử tiền thuốc"
    [con, het] = p["dong"]  # dòng thu được trước, dòng khoá sau
    assert (con["thanh_tien"], con["ly_do_khoa"]) == (15_000, None)
    assert het["thanh_tien"] is None and het["ly_do_khoa"]
    assert het_rx  # dòng hết vẫn in để khách biết mua nơi khác


async def test_in_don_chua_thu_khi_da_thu_bi_tu_choi(q: Quay) -> None:
    await _ke_het_va_con(q)
    await _thu(q)
    with pytest.raises(ConflictError, match="đã thu"):
        await don_chua_thu(q.pool, q.thu_ngan, q.visit_id)


# ── Việc 3: thu ở Cấp thuốc cho lượt KHÁM ────────────────────────────────────
async def test_cap_thuoc_doc_hoa_don_luot_kham_de_thu_tai_cho(q: Quay) -> None:
    await _ke_het_va_con(q)
    doc = await BanLeService(q.pool).doc(visit_id=q.visit_id, identity=q.thu_ngan)
    assert doc["duoc_thu"] is True
    assert doc["hoa_don"]["tong"] == 15_000
    assert doc["da_thu"] is False and doc["cho_xac_minh"] is None
