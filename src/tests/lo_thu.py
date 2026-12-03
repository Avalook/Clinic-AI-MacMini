"""Cho thuốc của test một lô THẬT ở quầy (30/11/2026).

Từ 30/11 chỉ bán / kê được thuốc có lô ở quầy hoặc kho (`thuoc.het_hang`). Bài kiểm
tiền / kê đơn không đo kho thì cần thuốc "đang có hàng" — hàm này nhập một lô lớn ở
QUẦY của MỌI cơ sở đang hoạt động (lượt test có thể ở bất kỳ cơ sở nào), ghi đúng sổ
RECEIVE như nhập thật. Bài kiểm kho tự nhập lô của mình, không dùng hàm này.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

import asyncpg
import pytest_asyncio


async def cap_lo(
    pool: Any, thuoc: str, *, so: int = 1000, don_vi: str | None = None
) -> list[str]:
    """Nhập `so` (đơn vị `don_vi`, mặc định đơn vị gốc của thuốc hoặc "viên") vào
    QUẦY mọi cơ sở đang hoạt động của phòng khám có thuốc. Trả id các lô."""
    async with pool.acquire() as conn:
        return await cap_lo_conn(conn, thuoc, so=so, don_vi=don_vi)


async def cap_lo_conn(
    conn: asyncpg.Connection, thuoc: str, *, so: int = 1000, don_vi: str | None = None
) -> list[str]:
    r = await conn.fetchrow(
        "SELECT clinic_id::text AS cid, nullif(btrim(don_vi_ban), '') AS goc"
        " FROM drug_catalog WHERE id = $1::uuid",
        str(thuoc),
    )
    assert r is not None, thuoc
    ai = await conn.fetchval("SELECT id::text FROM staff ORDER BY id LIMIT 1")
    ra = []
    for loc in await conn.fetch(
        "SELECT id::text FROM clinic_location WHERE clinic_id = $1::uuid AND is_active",
        r["cid"],
    ):
        lo = await conn.fetchval(
            "INSERT INTO drug_batch (clinic_id, drug_catalog_id, batch_code,"
            " expiry_date, unit, location_id, noi_chua)"
            " VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6::uuid, 'QUAY')"
            " RETURNING id::text",
            r["cid"],
            str(thuoc),
            f"LOTHU-{uuid.uuid4().hex[:10]}",
            date(2099, 12, 31),
            don_vi or r["goc"] or "viên",
            loc["id"],
        )
        if so:  # so=0: lô đã về 0 — thuốc "có ở quầy" nhưng hết (03/12)
            await conn.execute(
                "INSERT INTO inventory_txn (clinic_id, drug_batch_id, txn_type,"
                " quantity, performed_by_staff_id) VALUES ($1::uuid, $2::uuid,"
                " 'RECEIVE', $3, $4::uuid)",
                r["cid"],
                lo,
                so,
                ai,
            )
        ra.append(str(lo))
    return ra


async def thuoc_ten(
    pool: Any,
    ten: str,
    *,
    clinic_id: str = "a0000000-0000-4000-8000-000000000001",
    gia: int | None = 5_000,
    ton: int = 1000,
    don_vi: str | None = None,
) -> str:
    """Thuốc trong danh mục mang ĐÚNG tên `ten` (có rồi thì dùng lại), kèm lô quầy
    `ton` theo `don_vi` (mặc định đơn vị gốc / "viên").

    30/11: kê bằng tên chỉ khớp thuốc có sẵn — bài kê tên gõ tay ("Thuốc khác")
    phải có thuốc ấy trong danh mục và đang có hàng."""
    thuoc = str(
        await pool.fetchval(
            "INSERT INTO drug_catalog (clinic_id, name_base, name_raw, unit_price)"
            " VALUES ($1::uuid, $2, $2, $3)"
            " ON CONFLICT (clinic_id, name_raw) DO UPDATE SET is_active = true"
            " RETURNING id::text",
            clinic_id,
            ten,
            gia,
        )
    )
    if ton:
        await cap_lo(pool, thuoc, so=ton, don_vi=don_vi)
    return thuoc


def thuoc_ke_co_hang(*ten: str) -> Any:
    """Fixture TỰ DÙNG cho một tệp test: mọi tên trong `ten` có trong danh mục và có
    lô. Gán vào biến cấp module: `_co_hang = thuoc_ke_co_hang("Thuốc khác")`."""

    @pytest_asyncio.fixture(autouse=True)
    async def _co_hang(q: Any) -> None:
        for t in ten:
            await thuoc_ten(q.pool, t)

    return _co_hang


async def cho_qua(*_a: object, **_k: object) -> None:
    """Cửa quyền giả cho qua — bài kê đơn không đo quyền."""
    return None


__all__ = ["cap_lo", "cap_lo_conn", "cho_qua", "thuoc_ke_co_hang", "thuoc_ten"]
