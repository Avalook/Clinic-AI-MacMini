"""Hai sổ tài chính còn thiếu việc nào không (lỗi T1).

Hai sổ cùng thiếu một việc thì phép cân ba khối vẫn bằng 0. Nên "Khớp" chỉ được nói
khi phép cân bằng 0 VÀ không còn việc nào chưa vào sổ.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

import asyncpg

from clinicai.events.catalogue import SO_DOANH_THU, SO_NGHIA_VU

# Hỏng = dòng giao DEAD, hoặc đứng sau một dòng DEAD của cùng đối tượng (worker giữ
# thứ tự nên không bao giờ tới lượt). ``chup_xong_luc``: việc sau đã ghi bù cho nó.
_CHUA_VAO_SO_SQL = """
WITH viec AS (
    SELECT d.event_id,
           bool_or(d.status = 'DEAD' OR EXISTS (
               SELECT 1 FROM public.event_delivery truoc
                WHERE truoc.consumer = d.consumer
                  AND truoc.clinic_id = d.clinic_id
                  AND truoc.aggregate_id = d.aggregate_id
                  AND truoc.status = 'DEAD'
                  AND truoc.aggregate_version < d.aggregate_version)) AS hong
      FROM public.event_delivery d
      JOIN public.domain_event e ON e.event_id = d.event_id
     WHERE d.clinic_id = $1::uuid AND d.consumer = ANY($2::text[])
       AND d.status <> 'DONE' AND d.chup_xong_luc IS NULL
       AND e.occurred_at < $3
     GROUP BY d.event_id
)
SELECT count(*) FILTER (WHERE NOT hong) AS dang_cho,
       count(*) FILTER (WHERE hong) AS hong,
       (SELECT count(*) FROM public.tai_chinh_moc m, jsonb_object_keys(m.nap_hong)
         WHERE m.clinic_id = $1::uuid) AS luot_dau_ky_hong
  FROM viec
"""


async def chua_vao_so(
    conn: asyncpg.Connection, clinic_id: str, den: datetime
) -> dict[str, int]:
    """Số việc xảy ra trước ``den`` mà chưa có trong sổ, và số lượt cũ chưa nạp được
    số đầu kỳ."""
    r = await conn.fetchrow(
        _CHUA_VAO_SO_SQL, clinic_id, [SO_DOANH_THU, SO_NGHIA_VU], den
    )
    return {k: int(r[k]) for k in ("dang_cho", "hong", "luot_dau_ky_hong")}


def tinh_trang_so(so_khach_lech: int, chua: Mapping[str, int]) -> str:
    """LECH · CHUA_DU (có việc hỏng) · DANG_CHO (máy đang ghi) · KHOP. Thuần."""
    if so_khach_lech:
        return "LECH"
    if chua["hong"] or chua["luot_dau_ky_hong"]:
        return "CHUA_DU"
    return "DANG_CHO" if chua["dang_cho"] else "KHOP"


__all__ = ["chua_vao_so", "tinh_trang_so"]
