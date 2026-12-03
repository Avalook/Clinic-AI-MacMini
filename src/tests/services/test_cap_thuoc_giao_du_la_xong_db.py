"""Cấp thuốc: dòng đã GIAO ĐỦ là xong dù chưa ai bấm "Chốt"; phiếu đã thu hiện
số tiền (Tuyền 03/12/2026: "thu tiền và giao rồi thì là 1, còn hiện ở đây làm gì").

    scripts/test-nhanh.sh src/tests/services/test_cap_thuoc_giao_du_la_xong_db.py
"""

# ruff: noqa: F811 — fixture `q` được IMPORT từ CP1.

from __future__ import annotations

from typing import Any

import pytest

from clinicai.services import ban_thuoc_service as bt
from clinicai.services.ban_le_service import BanLeService
from clinicai.services.pharmacy_service import PharmacyService
from clinicai.services.quay_thuoc_service import QuayThuocService
from tests.services.test_tien_thuoc_cp1_db import (  # noqa: F401
    Quay,
    _don,
    _nhap_lo,
    _thuoc,
    q,
)
from tests.services.test_tien_thuoc_cp3_db import _dong_da_xac_dinh, _huy_phieu, _thu

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _mac_dinh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "0")
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0")


async def _giao(q: Quay, rx: str, so: int) -> None:
    await PharmacyService(q.pool).cap_phat(
        identity=q.duoc_si, prescription_id=rx, drug_batch_id=None, so_luong=so
    )


async def _dong(q: Quay, rx: str) -> dict[str, Any] | None:
    man = await bt.man_nha_thuoc(q.pool, identity=q.duoc_si)
    for luot in man["luot"]:
        for d in luot["dong"]:
            if d["id"] == rx:
                return dict(d)
    return None


async def test_giao_du_hom_nay_la_xong_chua_chot(q: Quay) -> None:
    rx, drug = await _dong_da_xac_dinh(q, 5)
    await _nhap_lo(q, drug, 20)
    await _thu(q)
    await _giao(q, rx, 5)
    d = await _dong(q, rx)
    assert d is not None, "giao hôm nay vẫn thấy ở tab Xong hôm nay"
    assert (d["closed"], d["xong"]) == (False, True)


async def test_giao_mot_phan_chua_xong(q: Quay) -> None:
    rx, drug = await _dong_da_xac_dinh(q, 5)
    await _nhap_lo(q, drug, 20)
    await _thu(q)
    await _giao(q, rx, 2)
    d = await _dong(q, rx)
    assert d is not None and d["xong"] is False


async def test_giao_du_tu_hom_truoc_roi_khoi_cap_thuoc(q: Quay) -> None:
    rx, drug = await _dong_da_xac_dinh(q, 5)
    await _nhap_lo(q, drug, 20)
    await _thu(q)
    await _giao(q, rx, 5)
    await _lui_ngay_giao(q, rx)
    assert await _dong(q, rx) is None, "giao đủ từ hôm trước = hết việc, không treo"


async def _lui_ngay_giao(q: Quay, rx: str) -> None:
    await q.pool.execute(
        "UPDATE prescription SET dispensed_at = now() - interval '2 days'"
        " WHERE id = $1::uuid",
        rx,
    )


async def test_giao_mot_phan_tu_hom_truoc_van_hien(q: Quay) -> None:
    """Ngoài CAP_DU không đổi nghĩa: dòng chưa chốt, còn phải giao thì hiện mãi."""
    rx, drug = await _dong_da_xac_dinh(q, 5)
    await _nhap_lo(q, drug, 20)
    await _thu(q)
    await _giao(q, rx, 2)
    await _lui_ngay_giao(q, rx)
    d = await _dong(q, rx)
    assert d is not None and d["xong"] is False


async def test_luot_co_dong_giao_du_cu_va_dong_con_viec(q: Quay) -> None:
    du, thuoc_du = await _dong_da_xac_dinh(q, 3)
    con = await _don(q, 4, ten="dong con viec")
    thuoc_con = await _thuoc(q, ten=f"Còn việc {q.duoi}")
    await PharmacyService(q.pool).xac_dinh_thuoc(
        identity=q.duoc_si, prescription_id=con, drug_catalog_id=thuoc_con
    )
    await _nhap_lo(q, thuoc_du, 20)
    await _nhap_lo(q, thuoc_con, 20)
    await _thu(q)
    await _giao(q, du, 3)
    await _lui_ngay_giao(q, du)
    assert await _dong(q, du) is None, "dòng giao đủ hôm trước ẩn"
    d = await _dong(q, con)
    assert d is not None and d["xong"] is False, "lượt còn dòng chưa giao"


async def test_hoan_tac_giao_dong_giao_du_quay_lai_dang_xu_ly(q: Quay) -> None:
    rx, drug = await _dong_da_xac_dinh(q, 5)
    await _nhap_lo(q, drug, 20)
    await _thu(q)
    await _giao(q, rx, 5)
    d = await _dong(q, rx)
    assert d is not None and d["xong"] is True
    await PharmacyService(q.pool).hoan_tac_giao(
        identity=q.duoc_si,
        dispense_txn_id=d["xuat"][0]["dispense_txn_id"],
        ly_do="Giao nhầm",
    )
    d = await _dong(q, rx)
    assert d is not None and d["xong"] is False


async def _hai_dong_bo_tick_mot(q: Quay) -> tuple[str, str]:
    """Đơn hai thuốc; thu ngân bỏ tick dòng thứ hai (khách không mua)."""
    mua, thuoc_mua = await _dong_da_xac_dinh(q, 3)
    bo = await _don(q, 2, ten="dong khach khong mua")
    thuoc_bo = await _thuoc(q, ten=f"Không mua {q.duoi}")
    await PharmacyService(q.pool).xac_dinh_thuoc(
        identity=q.duoc_si, prescription_id=bo, drug_catalog_id=thuoc_bo
    )
    await _nhap_lo(q, thuoc_mua, 20)
    await _nhap_lo(q, thuoc_bo, 20)
    await QuayThuocService(q.pool).chon(
        prescription_id=bo, mua=False, identity=q.thu_ngan
    )
    return mua, bo


async def test_khach_khong_mua_luot_da_thu_la_xong_khong_con_chot(q: Quay) -> None:
    """Tuyền 03/12: "tạo bill thu tiền là giao thuốc rồi còn ấn giao cái gì"."""
    mua, bo = await _hai_dong_bo_tick_mot(q)
    await _thu(q)
    await _giao(q, mua, 3)
    d = await _dong(q, bo)
    assert d is not None, "thu hôm nay: vẫn thấy ở Xong hôm nay"
    assert (d["xong"], d["khong_mua"]) == (True, True)
    assert d["thao_tac"]["chot"] is False and d["thao_tac"]["giao_khong_lo"] is False
    dm = await _dong(q, mua)
    assert dm is not None and dm["xong"] is True and dm["thao_tac"]["chot"] is False


async def test_khach_khong_mua_chua_thu_van_con_viec(q: Quay) -> None:
    _mua, bo = await _hai_dong_bo_tick_mot(q)
    d = await _dong(q, bo)
    assert d is not None and (d["xong"], d["khong_mua"]) == (False, False)


async def test_khach_khong_mua_thu_tu_hom_truoc_roi_khoi_man(q: Quay) -> None:
    mua, bo = await _hai_dong_bo_tick_mot(q)
    await _thu(q)
    await _giao(q, mua, 3)
    async with q.pool.acquire() as conn:
        # Dựng ca "thu từ hôm kia" — trigger sổ tiền chặn mọi UPDATE (đúng ý),
        # nên tắt trigger cho riêng kết nối này của DB test tạm.
        await conn.execute("SET session_replication_role = replica")
        await conn.execute(
            "UPDATE payment_cycle SET created_at = now() - interval '2 days',"
            " paid_at = now() - interval '2 days'"
            " WHERE visit_id = $1::uuid",
            q.visit_id,
        )
        await conn.execute("SET session_replication_role = origin")
    await _lui_ngay_giao(q, mua)
    assert await _dong(q, bo) is None
    assert await _dong(q, mua) is None


async def test_khach_khong_mua_hoan_tac_lan_thu_quay_lai_con_viec(q: Quay) -> None:
    """Hoàn tác lần thu = lượt về chưa thu: dòng bỏ tick lại còn việc."""
    _mua, bo = await _hai_dong_bo_tick_mot(q)
    cyc = (await _thu(q))["payment_cycle_id"]
    d = await _dong(q, bo)
    assert d is not None and d["xong"] is True
    await _huy_phieu(q, cyc)
    d = await _dong(q, bo)
    assert d is not None and (d["xong"], d["khong_mua"]) == (False, False)


async def test_phieu_da_thu_tra_so_tien_va_hinh_thuc(q: Quay) -> None:
    _rx, drug = await _dong_da_xac_dinh(q, 3)
    await _nhap_lo(q, drug, 20)
    doc = await BanLeService(q.pool).doc(visit_id=q.visit_id, identity=q.thu_ngan)
    assert doc["da_thu_chi_tiet"] is None, "chưa thu thì không có khối đã thu"
    await _thu(q)
    doc = await BanLeService(q.pool).doc(visit_id=q.visit_id, identity=q.thu_ngan)
    ct = doc["da_thu_chi_tiet"]
    assert doc["da_thu"] is True
    assert ct["so_tien"] == doc["hoa_don"]["tong"] > 0
    assert ct["phuong_thuc"] == "CASH" and ct["luc"]
