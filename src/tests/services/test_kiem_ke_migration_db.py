"""Migration kiểm kê chạy lại không mất dữ liệu.

Chạy SQL migration trong giao dịch rồi ROLLBACK: migration cũ ghi đè hàm trigger
`kiem_ke_ca_phien_ban_hop_le` bằng bản cũ — để lại thì bài khác cùng worker gặp trigger
cũ và rớt tuỳ thứ tự (CI 08/12/2026).
"""

from __future__ import annotations

# ruff: noqa: F811 — fixture q / co được import từ CP1 / G7.
from decimal import Decimal
from pathlib import Path

import pytest

from clinicai.core.clock import hom_nay_vn
from clinicai.services.kiem_ke import lan
from tests.kiem_ca_cu import mo_phieu_cu
from tests.services.test_kho_quay_db import Co, co  # noqa: F401
from tests.services.test_kiem_ke_ca_db import _chot, _dem, _thuoc_co_ton
from tests.services.test_tien_thuoc_cp1_db import q  # noqa: F401

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

MIGRATION = (
    Path(__file__).resolve().parents[3]
    / "supabase/migrations/20261018120000_kiem_ke_ca_dinh_chinh.sql"
)


async def test_migration_dinh_chinh_chay_lai_khong_mat_du_lieu(co: Co) -> None:
    drug, _ = await _thuoc_co_ton(co)
    p = await mo_phieu_cu(
        co.q.pool, identity=co.ds, ngay=hom_nay_vn(), ca="TOI", loai="CUOI"
    )
    await _dem(co, p["id"], **{drug: 10})
    await _chot(co, p["id"])
    sua = await lan.sua_so_dem(
        co.q.pool, identity=co.ds, phieu_id=p["id"], ly_do="Thử migration"
    )
    async with co.q.pool.acquire() as conn:
        tx = conn.transaction()
        await tx.start()
        try:
            await conn.execute(MIGRATION.read_text())
            assert (
                await conn.fetchval(
                    "SELECT phien_ban FROM kiem_ke_ca WHERE id = $1::uuid", sua["id"]
                )
                == 2
            )
            assert await conn.fetchval(
                "SELECT dem FROM kiem_ke_ca_dong WHERE kiem_ke_ca_id = $1::uuid",
                p["id"],
            ) == Decimal(10)
        finally:
            await tx.rollback()
