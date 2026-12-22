"""Phòng khám nợ khách bao nhiêu ở MỘT lượt — đọc sổ nghĩa vụ (tài chính chặng 4).

Thay cho chiều PHAI_TRA của sổ nợ cũ (ngừng ghi từ chặng 4): ví + nhận trước +
chờ hoàn của phần ``luot:<visit>``. Test cũ kiểm "sổ nợ ghi PHAI_TRA = X" nay kiểm
cùng con số X ở đây.
"""

from __future__ import annotations

import asyncpg

from clinicai.events.catalogue import SO_NGHIA_VU
from tests.chay_nguoi_dua_tin import chay_ben_nhan


async def no_khach_luot(pool: asyncpg.Pool, visit_id: str) -> int:
    """Chạy bên nhận sổ nghĩa vụ rồi đọc số dư cuối của phần lượt."""
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    r = await pool.fetchval(
        "SELECT so_du_vi + so_du_nhan_truoc + so_du_cho_hoan FROM so_nghia_vu"
        " WHERE phan = 'luot:' || $1::text ORDER BY seq DESC LIMIT 1",
        str(visit_id),
    )
    return int(r or 0)
