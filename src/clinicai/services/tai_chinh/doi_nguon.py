"""Đối chiếu hai sổ với số TÍNH LẠI từ phiếu và dịch vụ (lỗi T1).

Bắt cả việc mất không dấu vết: dòng giao đã đóng mà sổ không có gì. Dùng đúng hàm mà
sổ dùng để biết phải ghi gì — còn dòng phải ghi nghĩa là sổ đang sai. Đọc nhiều nên chỉ
máy canh đêm gọi, báo cáo không gọi.
"""

from __future__ import annotations

from datetime import datetime

import asyncpg

from clinicai.events.catalogue import DANH_MUC, SO_DOANH_THU, SO_NGHIA_VU
from clinicai.services.tai_chinh.so_doanh_thu import doanh_thu_phai_ghi
from clinicai.services.tai_chinh.so_nghia_vu import nghia_vu_phai_ghi

#: Số lượt mỗi lần tính lại.
LUOT_MOI_NHOM = 100

_HAI_SO = [SO_DOANH_THU, SO_NGHIA_VU]

_LUOT_CO_VIEC_SQL = """
SELECT DISTINCT v.visit_id::text AS visit_id, v.clinic_patient_id::text AS khach
  FROM public.domain_event e
  JOIN public.visit v
    ON v.clinic_id = e.clinic_id AND v.visit_id::text = e.payload->>'visit_id'
  -- Không có mốc = sổ chạy từ đầu; có mốc mà chưa nạp xong thì hai sổ còn đang chờ.
  LEFT JOIN public.tai_chinh_moc m ON m.clinic_id = e.clinic_id
 WHERE coalesce(m.nap_xong, true)
   AND e.clinic_id = $1::uuid AND e.occurred_at >= greatest($2, m.bat_dau)
   AND e.occurred_at < $3 AND e.event_type = ANY($4::text[])
   -- Khách còn việc đang chờ ghi: số trong sổ chưa phải số cuối, để lần sau.
   AND NOT EXISTS (
       SELECT 1 FROM public.event_delivery d
        WHERE d.clinic_id = e.clinic_id AND d.consumer = ANY($5::text[])
          AND d.status <> 'DONE' AND d.chup_xong_luc IS NULL
          AND d.clinic_patient_id = v.clinic_patient_id)
 ORDER BY 1
"""


async def khach_lech_nguon(
    conn: asyncpg.Connection, clinic_id: str, *, tu: datetime, den: datetime
) -> set[str]:
    """Khách có việc trong ``[tu, den)`` mà sổ khác số tính lại lúc này."""
    ten = [m for m, s in DANH_MUC.items() if set(_HAI_SO) & set(s.consumers)]
    lech: set[str] = set()
    # Một ảnh chụp: sổ và nguồn đọc cùng một thời điểm.
    async with conn.transaction(isolation="repeatable_read", readonly=True):
        rows = await conn.fetch(_LUOT_CO_VIEC_SQL, clinic_id, tu, den, ten, _HAI_SO)
        for i in range(0, len(rows), LUOT_MOI_NHOM):
            khach_cua = {
                str(r["visit_id"]): str(r["khach"]) for r in rows[i : i + LUOT_MOI_NHOM]
            }
            luot = list(khach_cua)
            dt, chu = await doanh_thu_phai_ghi(conn, clinic_id, luot)
            lech |= {chu[d[0]] for d in dt}
            nv = await nghia_vu_phai_ghi(
                conn, clinic_id, luot, sorted(set(khach_cua.values()))
            )
            lech |= {d[0] for d in nv}
    return lech


__all__ = ["khach_lech_nguon"]
