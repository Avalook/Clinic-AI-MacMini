"""Huỷ phiếu thu thuốc / Hoàn tác giao sau khi khách trả thuốc (24/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_huy_thuoc_sau_khach_tra_db.py

Mỗi ca chạy ở cả hai chế độ: bán không gắn lô (mặc định) và bắt buộc chọn lô.
"""

# ruff: noqa: F811 — fixture q được import từ CP1.

from __future__ import annotations

import uuid
from typing import Any

import pytest

from clinicai.services.khach_tra_thuoc.hoan_tac import hoan_tac_phieu_hoan
from clinicai.services.pharmacy_service import PharmacyService
from tests.services.khach_tra_moi import tra_thuoc
from tests.services.test_tien_thuoc_cp1_db import Quay, q  # noqa: F401
from tests.services.test_tien_thuoc_cp3_db import (
    _giao,
    _huy_phieu,
    _san_sang,
    _thu,
    _ton,
)

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

TON_DAU = 20


@pytest.fixture(params=["0", "1"], ids=["khong-gan-lo", "bat-buoc-lo"], autouse=True)
def _che_do(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "0")
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", request.param)


async def _da_giao(q: Quay, so: int = 5) -> dict[str, str]:
    """Đơn `so` viên đã thu, đã giao từ một lô có 20 viên."""
    rx, _, lo = await _san_sang(q, so, TON_DAU)
    lan = str((await _thu(q))["payment_cycle_id"])
    await _giao(q, rx, lo, so)
    return {"rx": rx, "lo": lo, "lan": lan, "xuat": await _lan_giao(q, rx)}


async def _lan_giao(q: Quay, rx: str) -> str:
    """Lần giao mới nhất của dòng đơn."""
    return str(
        await q.pool.fetchval(
            "SELECT id FROM inventory_txn WHERE txn_type = 'DISPENSE'"
            " AND ref_id = $1::uuid ORDER BY performed_at DESC LIMIT 1",
            rx,
        )
    )


async def _tra(q: Quay, g: dict[str, str], so: int) -> str:
    return str((await tra_thuoc(q.pool, q.duoc_si, g["xuat"], so))["id"])


async def _go_tra(q: Quay, phieu: str) -> dict[str, Any]:
    return await hoan_tac_phieu_hoan(
        q.pool,
        identity=q.duoc_si,
        khoa_gui=uuid.uuid4().hex,
        phieu_id=phieu,
        ly_do="Ghi nhầm khách",
    )


async def _go_giao(q: Quay, g: dict[str, str]) -> None:
    await PharmacyService(q.pool).hoan_tac_giao(
        identity=q.duoc_si, dispense_txn_id=g["xuat"], ly_do="Giao nhầm khách"
    )


# ── Khách trả ghi nhầm, đã hoàn tác: huỷ phiếu và Hoàn tác giao vẫn phải chạy ──


async def test_huy_phieu_sau_khi_hoan_tac_lan_tra(q: Quay) -> None:
    g = await _da_giao(q)
    await _go_tra(q, await _tra(q, g, 2))
    await _huy_phieu(q, g["lan"])
    assert await _ton(q, g["lo"]) == TON_DAU


async def test_huy_phieu_khi_con_mot_lan_tra_that(q: Quay) -> None:
    """Trả nhầm 2 (đã hoàn tác) rồi trả thật 1: huỷ phiếu đưa nốt 4 viên về."""
    g = await _da_giao(q)
    await _go_tra(q, await _tra(q, g, 2))
    await _tra(q, g, 1)
    await _huy_phieu(q, g["lan"])
    assert await _ton(q, g["lo"]) == TON_DAU


async def test_hoan_tac_giao_sau_khi_hoan_tac_lan_tra(q: Quay) -> None:
    g = await _da_giao(q)
    await _go_tra(q, await _tra(q, g, 2))
    await _go_giao(q, g)
    assert await _ton(q, g["lo"]) == TON_DAU


async def test_huy_phieu_khi_lan_tra_bi_go_sau_hoan_tac_giao(q: Quay) -> None:
    """Trả 2 → Hoàn tác giao → gỡ phiếu trả: số trong máy đã hụt 2, nhưng huỷ phiếu
    thu vẫn phải chạy — người dùng không bị kẹt."""
    g = await _da_giao(q)
    phieu = await _tra(q, g, 2)
    await _go_giao(q, g)
    await _go_tra(q, phieu)
    await _huy_phieu(q, g["lan"])
    assert await q.pool.fetchval(
        "SELECT status = 'VOIDED' FROM payment_cycle WHERE payment_cycle_id = $1::uuid",
        g["lan"],
    )
