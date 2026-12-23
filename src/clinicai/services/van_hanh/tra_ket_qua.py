"""Trả kết quả xét nghiệm của ngày khám liền trước ngày đang xem.

Xét nghiệm gửi đối tác lấy trạng thái từ bàn xét nghiệm (``doc_viec``); xét nghiệm làm
tại phòng khám đọc từ chỉ định và tệp kết quả. Đơn vị đếm là KHÁCH, không phải tờ.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

import asyncpg

from clinicai.core.clock import hom_nay_vn
from clinicai.services.van_hanh.xep_hang import hang_cua_khach_xn, nhom_benh_cua
from clinicai.services.xet_nghiem.ban import doc_viec
from clinicai.services.xet_nghiem.trang_thai import buoc_tra_ket_qua

_NGAY_TRUOC_SQL = """
SELECT max((v.checked_in_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date)
  FROM public.visit v
  LEFT JOIN public.appointment a
    ON a.id = v.appointment_id AND a.clinic_id = v.clinic_id
 WHERE v.clinic_id = $1::uuid AND NOT coalesce(v.ban_le, false)
   AND (v.checked_in_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date < $2::date
   AND ($3::uuid IS NULL OR coalesce(v.location_id, a.location_id) = $3::uuid)
"""

#: $1 clinic · $2 ngày khám · $3 cơ sở. ``tra_luc_ve``: kết quả có trước khi khách về
#: thì khách nhận ngay trong lượt khám.
_XN_SQL = """
SELECT o.id::text AS id, o.service_name, v.clinic_patient_id::text AS khach_id,
       v.checked_in_at AS luc, p.full_name AS ten_khach, p.patient_code AS ma_bn,
       bs.full_name AS bac_si, coalesce(sv.code, sa.code) AS loai_ma,
       coalesce(sv.name, sa.name) AS loai,
       (x.service_order_id IS NOT NULL) AS doi_tac,
       o.exec_status IN ('in_progress', 'performed') AS dang_lam,
       (o.ket_qua_luc IS NOT NULL OR tep.co) AS co_kq, tep.da_gui,
       o.ket_qua_luc <= coalesce(v.closed_at, v.finalized_at, v.exam_completed_at)
           AS tra_luc_ve,
       bao.ket_qua AS bao_kq
  FROM public.service_order o
  JOIN public.visit v ON v.visit_id = o.visit_id AND v.clinic_id = o.clinic_id
  LEFT JOIN public.appointment a
    ON a.id = v.appointment_id AND a.clinic_id = v.clinic_id
  LEFT JOIN public.service_type sv ON sv.id = v.service_type_id
  LEFT JOIN public.service_type sa ON sa.id = a.service_type_id
  LEFT JOIN public.staff bs ON bs.id = coalesce(v.attending_doctor_id, a.doctor_id)
  LEFT JOIN public.patient p
    ON p.clinic_patient_id = v.clinic_patient_id AND p.clinic_id = v.clinic_id
  LEFT JOIN public.xet_nghiem_viec x
    ON x.service_order_id = o.id AND x.clinic_id = o.clinic_id
  CROSS JOIN LATERAL (
       SELECT count(*) > 0 AS co, coalesce(bool_or(t.gui_luc IS NOT NULL), false)
              AS da_gui
         FROM public.v_tep_ket_qua_hieu_luc t
        WHERE t.clinic_id = o.clinic_id AND t.service_order_id = o.id
          AND coalesce(t.xac_nhan_trang_thai, '') <> 'TU_CHOI') tep
  LEFT JOIN LATERAL (
       SELECT c.ket_qua FROM public.tuong_tac_cskh c
        WHERE c.clinic_id = v.clinic_id AND c.clinic_patient_id = v.clinic_patient_id
          AND c.loai = 'TRA_KQ' AND c.huy_luc IS NULL
          AND c.xay_ra_luc >= v.checked_in_at
        ORDER BY c.xay_ra_luc DESC LIMIT 1) bao ON true
 WHERE o.clinic_id = $1::uuid AND o.exec_status NOT IN ('draft', 'cancelled')
   AND NOT coalesce(v.ban_le, false)
   AND (v.checked_in_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date = $2::date
   AND ($3::uuid IS NULL OR coalesce(v.location_id, a.location_id) = $3::uuid)
   AND (x.service_order_id IS NOT NULL OR o.node_code LIKE 'DICHVU-LAYMAU%'
        OR o.node_code LIKE 'DICHVU-XETNGHIEM%' OR o.node_code LIKE 'DICHVU-SANGLOC%')
 ORDER BY v.checked_in_at, o.created_at
"""


def buoc_tai_phong_kham(r: Mapping[str, Any]) -> int:
    """Xét nghiệm làm tại phòng khám: 0 chưa làm, 1 đã làm, 2 có kết quả, 3 đã trả."""
    if r["co_kq"]:
        return 3 if r["da_gui"] or r["tra_luc_ve"] else 2
    return 1 if r["dang_lam"] else 0


async def khach_xet_nghiem(
    conn: asyncpg.Connection, clinic_id: str, ngay: date, co_so: str | None
) -> tuple[date | None, list[dict[str, Any]]]:
    """(ngày khám liền trước ``ngay``, từng khách có chỉ định xét nghiệm hôm ấy)."""
    truoc = await conn.fetchval(_NGAY_TRUOC_SQL, clinic_id, ngay, co_so)
    if truoc is None:
        return None, []
    rows = await conn.fetch(_XN_SQL, clinic_id, truoc, co_so)
    ids = [r["id"] for r in rows if r["doi_tac"]]
    viec = (
        await doc_viec(conn, clinic_id, hom_nay=hom_nay_vn(), order_ids=ids)
        if ids
        else []
    )
    ma = {v["order_id"]: v["trang_thai"]["ma"] for v in viec}
    nhom: dict[str, list[tuple[asyncpg.Record, int]]] = {}
    for r in rows:
        b = buoc_tra_ket_qua(ma[r["id"]]) if r["id"] in ma else buoc_tai_phong_kham(r)
        nhom.setdefault(r["khach_id"], []).append((r, b))
    return truoc, [_muc_khach_xn(ds) for ds in nhom.values()]


def _muc_khach_xn(ds: list[tuple[Any, int]]) -> dict[str, Any]:
    r = ds[0][0]
    chu = {0: "chưa làm", 1: "chờ kết quả", 2: "có kết quả", 3: "đã trả"}
    return {
        **{k: r[k] for k in ("id", "luc", "loai", "ten_khach", "ma_bn", "bac_si")},
        "cot": nhom_benh_cua(r["loai_ma"]),
        "hang": hang_cua_khach_xn(
            [b for _, b in ds],
            da_bao=r["bao_kq"] == "DA_LIEN_HE",
            hoi_bac_si=r["bao_kq"] == "CAN_BAC_SI",
        ),
        "ghi_chu": ", ".join(f"{x['service_name']}: {chu[b]}" for x, b in ds),
    }


__all__ = ["buoc_tai_phong_kham", "khach_xet_nghiem"]
