"""Dựng NỢ CŨ "đã giao, chưa gắn lô" cho test (30/11/2026).

Trước 30/11 thu tiền thuốc thiếu hàng vẫn giao và ghi `thuoc_giao_chua_gan_lo`
(`PharmacyService._giao_khong_lo`). Tuyền chốt bỏ luật đó: không đường nào trong app
tạo dòng nợ MỚI nữa — nhưng prod còn dòng treo cần gán lô (`gan_lo_da_giao`), kiểm ca
vẫn cộng bù, sổ chờ gán vẫn trừ khỏi số còn bán được. Test các đường ấy dựng nợ cũ
bằng đúng hai thứ `_giao_khong_lo` từng ghi: dòng sổ chờ + số đã giao của dòng đơn.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import asyncpg


async def tao_no_cu(
    pool: asyncpg.Pool,
    *,
    prescription_id: str,
    so: Any,
    staff_id: str,
) -> str:
    """Ghi như `_giao_khong_lo` cũ: +`so` đã giao, một dòng chờ gán lô.
    Trả id dòng chờ."""
    luong = Decimal(str(so))
    async with pool.acquire() as conn, conn.transaction():
        r = await conn.fetchrow(
            "SELECT clinic_id::text, drug_catalog_id::text FROM prescription"
            " WHERE id = $1::uuid FOR UPDATE",
            prescription_id,
        )
        assert r is not None, prescription_id
        await conn.execute(
            "UPDATE prescription SET dispensed_qty = dispensed_qty + $2,"
            " dispensed_at = now(), dispensed_by_staff_id = $3::uuid,"
            " updated_at = now() WHERE id = $1::uuid",
            prescription_id,
            luong,
            staff_id,
        )
        return str(
            await conn.fetchval(
                "INSERT INTO thuoc_giao_chua_gan_lo"
                " (clinic_id, prescription_id, drug_catalog_id, so_luong, giao_boi)"
                " VALUES ($1::uuid, $2::uuid, $3::uuid, $4, $5::uuid)"
                " RETURNING id::text",
                r["clinic_id"],
                prescription_id,
                r["drug_catalog_id"],
                luong,
                staff_id,
            )
        )


__all__ = ["tao_no_cu"]
