"""Bốn số dư của một khách tại một thời điểm — đọc từ sổ nghĩa vụ.

Chặng 3 (kế hoạch mục 4.5, 4.6). Ví, nhận trước, chờ hoàn là phòng khám nợ khách;
khách nợ là khách nợ phòng khám. Số dư tại ``luc`` = cộng mọi dòng sổ có giờ sự
việc trước ``luc`` — đọc lại hôm nào cũng ra cùng số.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime

import asyncpg


@dataclasses.dataclass(frozen=True)
class SoDu:
    """VND. ``vi``: tiền khách để lại, dùng được lần sau. ``nhan_truoc``: đã trả
    cho việc chưa làm. ``cho_hoan``: đã hứa trả, chưa chi. ``khach_no``: đã làm
    (đã ghi doanh thu) mà chưa trả."""

    vi: int
    nhan_truoc: int
    cho_hoan: int
    khach_no: int


async def so_du(
    conn: asyncpg.Connection,
    *,
    clinic_id: str,
    clinic_patient_id: str,
    luc: datetime,
) -> SoDu:
    """Bốn số dư của khách ngay trước ``luc``."""
    raise NotImplementedError("Sổ nghĩa vụ — chặng 3 kế hoạch tài chính.")
