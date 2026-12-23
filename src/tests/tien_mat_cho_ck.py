"""Sổ gốc: tiền mặt của phiếu trả trộn vào két lúc LẬP phiếu, không phải lúc chuyển
khoản về (tính riêng, không gọi hàm nào của phần mềm — dùng làm đáp án đối chiếu)."""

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
    """(vào két, ra két) trong ``[tu, den)``, cộng thêm vào số tính theo giờ tiền về.

    Phiếu còn chờ hoặc huỷ lúc chờ: tiền mặt vào lúc lập, ra lúc huỷ. Phiếu mà chuyển
    khoản đã về: nơi gọi đã tính cả phiếu ở giờ tiền về, nên ở đây chuyển phần tiền mặt
    về giờ lập — cộng ở giờ lập, bớt ở giờ tiền về (cùng khung thì bù nhau thành 0)."""
    dong = await pool.fetch(
        "SELECT c.status, c.created_at, c.paid_at, c.closed_at, p.so_tien"
        "  FROM payment_cycle c"
        "  JOIN payment_cycle_phan p"
        "    ON p.cycle_id = c.payment_cycle_id AND p.hinh_thuc = 'CASH'"
        " WHERE c.clinic_id = $1::uuid"
        "   AND EXISTS (SELECT 1 FROM payment_cycle_phan k"
        "                WHERE k.cycle_id = c.payment_cycle_id"
        "                  AND k.hinh_thuc = 'TRANSFER')",
        clinic,
    )
    trong = trong_khung(tu, den)
    vao = ra = 0
    for r in dong:
        so = int(r["so_tien"])
        vao += so * (trong(r["created_at"]) - trong(r["paid_at"]))
        if r["status"] == "CANCELLED":
            ra += so * trong(r["closed_at"])
    return vao, ra
