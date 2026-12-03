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
from tests.services.test_tien_thuoc_cp1_db import Quay, _nhap_lo, q  # noqa: F401
from tests.services.test_tien_thuoc_cp3_db import _dong_da_xac_dinh, _thu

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
    await q.pool.execute(
        "UPDATE prescription SET dispensed_at = now() - interval '2 days'"
        " WHERE id = $1::uuid",
        rx,
    )
    assert await _dong(q, rx) is None, "giao đủ từ hôm trước = hết việc, không treo"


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
