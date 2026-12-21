"""Số dư nghĩa vụ của một khách tại một thời điểm — đọc từ sổ nghĩa vụ.

Chặng 3 (kế hoạch mục 4.5, 4.6). Ví, nhận trước, chờ hoàn là phòng khám nợ khách;
khách nợ là khách nợ phòng khám; nợ đã xoá là phần nợ quản lý đã xoá (còn hiệu
lực). Số dư tại ``luc`` = dòng cuối trước ``luc`` của từng phần, cộng lại — đọc lại
hôm nào cũng ra cùng số.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime

import asyncpg


@dataclasses.dataclass(frozen=True)
class SoDu:
    """VND. ``vi``: tiền khách để lại, dùng được lần sau. ``nhan_truoc``: đã trả
    cho việc chưa làm. ``cho_hoan``: đã hứa trả, chưa chi. ``khach_no``: đã làm
    (đã ghi doanh thu) mà chưa trả. ``no_da_xoa``: nợ quản lý đã xoá, tính tới nay
    — phương trình cân trừ phần tăng của nó (kế hoạch 4.6)."""

    vi: int
    nhan_truoc: int
    cho_hoan: int
    khach_no: int
    no_da_xoa: int = 0


_SO_DU_SQL = """
SELECT coalesce(sum(so_du_vi), 0) AS vi,
       coalesce(sum(so_du_nhan_truoc), 0) AS nhan_truoc,
       coalesce(sum(so_du_cho_hoan), 0) AS cho_hoan,
       coalesce(sum(so_du_khach_no), 0) AS khach_no,
       coalesce(sum(so_du_no_da_xoa), 0) AS no_da_xoa
  FROM (SELECT DISTINCT ON (phan) so_du_vi, so_du_nhan_truoc, so_du_cho_hoan,
               so_du_khach_no, so_du_no_da_xoa
          FROM public.so_nghia_vu
         WHERE clinic_id = $1::uuid AND clinic_patient_id = $2::uuid AND luc < $3
         ORDER BY phan, seq DESC) cuoi
"""


async def so_du(
    conn: asyncpg.Connection,
    *,
    clinic_id: str,
    clinic_patient_id: str,
    luc: datetime,
) -> SoDu:
    """Số dư của khách ngay trước ``luc``."""
    r = await conn.fetchrow(_SO_DU_SQL, clinic_id, clinic_patient_id, luc)
    assert r is not None
    return SoDu(
        int(r["vi"]),
        int(r["nhan_truoc"]),
        int(r["cho_hoan"]),
        int(r["khach_no"]),
        int(r["no_da_xoa"]),
    )
