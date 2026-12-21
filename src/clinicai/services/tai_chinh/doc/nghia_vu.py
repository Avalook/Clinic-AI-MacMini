"""Số dư nghĩa vụ của một khách tại một thời điểm — đọc từ sổ nghĩa vụ.

Chặng 3 (kế hoạch mục 4.5, 4.6). Ví, nhận trước, chờ hoàn là phòng khám nợ khách;
khách nợ là khách nợ phòng khám; nợ đã xoá là phần nợ quản lý đã xoá (còn hiệu
lực). Số dư tại ``luc`` = dòng cuối trước ``luc`` của từng phần, cộng lại — đọc lại
hôm nào cũng ra cùng số.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime
from typing import Any

import asyncpg

from clinicai.services.co_so_bao_cao import sql_cua_co_so_ngung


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


_VI_CAC_KHACH_SQL = """
SELECT clinic_patient_id::text AS khach, sum(so_du_vi) AS vi
  FROM (SELECT DISTINCT ON (clinic_patient_id, phan) clinic_patient_id, so_du_vi
          FROM public.so_nghia_vu
         WHERE clinic_id = $1::uuid AND clinic_patient_id::text = ANY($2::text[])
         ORDER BY clinic_patient_id, phan, seq DESC) cuoi
 GROUP BY clinic_patient_id
"""


async def vi_cac_khach(
    conn: asyncpg.Connection, clinic_id: str, khach_ids: list[str | None]
) -> dict[str, int]:
    """Ví hiện tại theo sổ của nhiều khách (để HIỂN THỊ ở quầy; > 0 mới có mặt).
    Lệnh trả bằng ví tự tính lại từ sự việc (``tai_chinh/vi.py``)."""
    ids = sorted({str(k) for k in khach_ids if k})
    rows = await conn.fetch(_VI_CAC_KHACH_SQL, clinic_id, ids) if ids else []
    return {str(r["khach"]): int(r["vi"]) for r in rows if int(r["vi"]) > 0}


#: Lượt còn TIỀN THỪA TRONG VÍ (3d — thay sổ nợ chiều PHAI_TRA): phần lượt có ví
#: > 0, tính tới phần khách đã tiêu (không quá ví cả khách). Một câu hỏi — một
#: truy vấn, dùng chung cho quầy thu (kéo lượt cũ về) và việc tồn ở /hoa-don.
#: Tham số $1 = phòng khám; ghép vào truy vấn khác thì giữ $1 là phòng khám.
VI_LUOT_MO_SQL = """
SELECT w.visit_id, w.clinic_patient_id, w.loai, w.luc,
       least(w.so_du_vi, w.vi_khach) AS so_tien
  FROM (SELECT c.*,
               sum(c.so_du_vi) OVER (PARTITION BY c.clinic_patient_id) AS vi_khach
          FROM (SELECT DISTINCT ON (clinic_patient_id, phan)
                       clinic_patient_id, phan, visit_id, so_du_vi, loai, luc
                  FROM public.so_nghia_vu
                 WHERE clinic_id = $1::uuid
                 ORDER BY clinic_patient_id, phan, seq DESC) c) w
 WHERE w.phan LIKE 'luot:%' AND least(w.so_du_vi, w.vi_khach) > 0
"""

_VI_LUOT_MO_DOC_SQL = (
    "SELECT w.visit_id::text AS visit_id, w.clinic_patient_id::text AS patient_id,"
    " w.loai, w.luc, w.so_tien, p.full_name AS ten, p.patient_code AS ma_bn,"
    " v.created_at AS luot_tao_luc, v.closed_at AS luot_dong_luc"
    " FROM (" + VI_LUOT_MO_SQL + ") w"
    " JOIN public.patient p ON p.clinic_patient_id = w.clinic_patient_id"
    " LEFT JOIN public.visit v ON v.clinic_id = $1::uuid AND v.visit_id = w.visit_id"
    " WHERE ($2::uuid IS NULL"
    "        OR public.co_so_cua_luot($1::uuid, w.visit_id) = $2::uuid)"
    # Không chọn cơ sở → không đếm lượt của cơ sở NGỪNG (như sổ nợ cũ).
    "   AND ($2::uuid IS NOT NULL OR NOT "
    + sql_cua_co_so_ngung("$1", "public.co_so_cua_luot($1::uuid, w.visit_id)")
    + ") ORDER BY w.luc DESC"
)


async def vi_luot_mo(
    conn: asyncpg.Connection, clinic_id: str, co_so: str | None = None
) -> list[dict[str, Any]]:
    """Các lượt còn tiền thừa trong ví (mọi ngày): lượt, khách, ``so_tien``,
    ``luc`` (giờ dòng sổ), ngày thật của lượt."""
    rows = await conn.fetch(_VI_LUOT_MO_DOC_SQL, clinic_id, co_so)
    return [{**dict(r), "so_tien": int(r["so_tien"])} for r in rows]
