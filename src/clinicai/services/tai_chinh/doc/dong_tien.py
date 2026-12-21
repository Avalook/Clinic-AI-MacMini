"""Dòng tiền — tiền thật vào trừ tiền thật ra, theo GIỜ XẢY RA của từng việc.

Chặng 1 (kế hoạch mục 6). Luật đã chốt:
- tiền mặt tính lúc thu; chuyển khoản tính lúc xác minh tiền về (lần chờ chưa về
  thì chưa là tiền);
- huỷ phiếu tính lúc huỷ, hoàn tính lúc chi xong (``completed_at``), không kéo
  ngược về ngày thu;
- đổi hình thức thu tính ngày đổi, không đổi số ngày cũ.
"""

from __future__ import annotations

from datetime import datetime

import asyncpg


async def thuc_thu_rong(
    conn: asyncpg.Connection,
    *,
    clinic_id: str,
    clinic_patient_id: str,
    tu: datetime,
    den: datetime,
) -> int:
    """Tiền vào ròng (VND) của khách trong ``[tu, den)``: thu − huỷ − hoàn đã chi."""
    raise NotImplementedError("Dòng tiền một luật — chặng 1 kế hoạch tài chính.")
