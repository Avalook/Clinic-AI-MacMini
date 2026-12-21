"""Doanh thu thuần — đọc từ sổ doanh thu, chia theo giờ sự việc.

Chặng 2 (kế hoạch mục 4.4). Doanh thu ghi khi dịch vụ LÀM XONG (thuốc, vật tư:
lúc thu), theo giá trị sau giảm; hoàn tác làm xong, khách trả lại, giảm giá sau
là dòng đảo / giảm trừ ở NGÀY XẢY RA — ngày cũ không đổi số.
"""

from __future__ import annotations

from datetime import datetime

import asyncpg


async def doanh_thu_thuan(
    conn: asyncpg.Connection,
    *,
    clinic_id: str,
    clinic_patient_id: str,
    tu: datetime,
    den: datetime,
) -> int:
    """Doanh thu thuần (VND) của khách trong ``[tu, den)``: ghi nhận − đảo − giảm."""
    raise NotImplementedError("Sổ doanh thu — chặng 2 kế hoạch tài chính.")
