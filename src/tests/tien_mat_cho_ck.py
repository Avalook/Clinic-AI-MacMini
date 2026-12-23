"""Sổ gốc: tiền mặt của phiếu trả trộn mà chuyển khoản chưa về (tính riêng, không gọi
hàm nào của phần mềm — dùng làm đáp án đối chiếu)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

import asyncpg


def trong_khung(tu: datetime, den: datetime) -> Callable[[Any], bool]:
    """Hàm hỏi "giờ này có nằm trong ``[tu, den)`` không"; ô trống là không."""

    def trong(t: Any) -> bool:
        return isinstance(t, datetime) and tu <= t < den

    return trong


async def tien_mat_cho_ck(
    pool: asyncpg.Pool, clinic: str, tu: datetime, den: datetime
) -> tuple[int, int]:
    """(vào két lúc lập phiếu, ra két lúc huỷ khi còn chờ) trong ``[tu, den)``."""
    r = await pool.fetchrow(
        "SELECT coalesce(sum(p.so_tien) FILTER (WHERE c.created_at >= $2"
        "                                        AND c.created_at < $3), 0) AS vao,"
        "       coalesce(sum(p.so_tien) FILTER (WHERE c.status = 'CANCELLED'"
        "             AND c.closed_at >= $2 AND c.closed_at < $3), 0) AS ra"
        "  FROM payment_cycle c JOIN payment_cycle_phan p"
        "    ON p.cycle_id = c.payment_cycle_id AND p.hinh_thuc = 'CASH'"
        " WHERE c.clinic_id = $1::uuid"
        "   AND c.status IN ('PENDING_VERIFICATION', 'CANCELLED')",
        clinic,
        tu,
        den,
    )
    return int(r["vao"]), int(r["ra"])
