"""Bác sĩ của ngày: khám bao nhiêu khách theo ca, chỉ định và thực hiện dịch vụ gì."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any

import asyncpg

from clinicai.core.shifts import CAC_CA
from clinicai.services.bac_si_ky import bac_si_ky_in, sql_join_bac_si_chi_dinh

CHUA_RO = "Chưa rõ bác sĩ"

#: $1 clinic · $2 ngày · $3 cơ sở. "Chỉ định" theo lúc ra chỉ định, "thực hiện" theo lúc
#: làm xong: khách mang chỉ định sang hôm sau thì hai cột ở hai ngày.
_DICH_VU_SQL = f"""
SELECT o.id::text AS id, coalesce(o.service_name, o.node_code) AS ten,
       bscd.id::text AS chi_dinh_id, bscd.full_name AS chi_dinh_ten,
       o.performed_by::text AS performed_by, o.bac_si_lam_id::text AS bac_si_lam_id,
       o.finished_at,
       (o.created_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date = $2::date AS la_chi_dinh,
       (o.exec_status = 'performed'
        AND (o.finished_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date = $2::date)
           IS TRUE AS la_thuc_hien
  FROM public.service_order o
  JOIN public.visit v ON v.visit_id = o.visit_id AND v.clinic_id = o.clinic_id
  LEFT JOIN public.appointment a
    ON a.id = v.appointment_id AND a.clinic_id = v.clinic_id
  {sql_join_bac_si_chi_dinh("o", "bscd")}
 WHERE o.clinic_id = $1::uuid AND o.exec_status NOT IN ('draft', 'cancelled')
   AND ((o.created_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date = $2::date
        OR (o.finished_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date = $2::date)
   AND ($3::uuid IS NULL OR coalesce(v.location_id, a.location_id) = $3::uuid)
"""

Khoa = tuple[str | None, str, str]


def theo_bac_si_ca(luot: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Mỗi bác sĩ một dòng: số khách từng ca và cả ngày. Thuần."""
    ten: dict[str | None, str] = {}
    so: Counter[tuple[str | None, str]] = Counter()
    for v in luot:
        ten[v["bac_si_id"]] = v["bac_si"] or CHUA_RO
        so[(v["bac_si_id"], v["ca"])] += 1
    return [
        {
            "ten": t,
            "tong": sum(so[(i, ca)] for ca in CAC_CA),
            "ca": {ca: so[(i, ca)] for ca in CAC_CA},
        }
        for i, t in sorted(ten.items(), key=lambda x: (x[0] is None, x[1]))
    ]


def _kham_cua_luot(
    luot: Iterable[Mapping[str, Any]], chi_dinh: Counter[Khoa], lam: Counter[Khoa]
) -> None:
    """Buổi khám cũng là việc của bác sĩ ("Khám thai 1 / 1" trong mẫu). Buổi điều trị
    không tính: dịch vụ của buổi đã có chỉ định riêng."""
    for v in luot:
        if v["dieu_tri"]:
            continue
        k = (v["bac_si_id"], v["bac_si"] or CHUA_RO, f"Khám: {v['loai'] or 'khác'}")
        chi_dinh[k] += 1
        lam[k] += int(v["kham_xong"])


async def theo_bac_si_dich_vu(
    conn: asyncpg.Connection,
    clinic_id: str,
    ngay: date,
    co_so: str | None,
    luot: Iterable[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Bác sĩ × dịch vụ: số chỉ định, số thực hiện trong ngày."""
    chi_dinh: Counter[Khoa] = Counter()
    lam: Counter[Khoa] = Counter()
    _kham_cua_luot(luot, chi_dinh, lam)
    for r in await conn.fetch(_DICH_VU_SQL, clinic_id, ngay, co_so):
        if r["la_chi_dinh"]:
            chi_dinh[(r["chi_dinh_id"], r["chi_dinh_ten"] or CHUA_RO, r["ten"])] += 1
        if r["la_thuc_hien"]:
            bs = await bac_si_ky_in(
                conn,
                clinic_id=clinic_id,
                service_order_id=r["id"],
                nguoi_bam=(r["performed_by"], r["bac_si_lam_id"]),
                luc=r["finished_at"],
            )
            lam[(bs.id if bs else None, (bs and bs.ten) or CHUA_RO, r["ten"])] += 1
    return [
        {"bac_si": k[1], "dich_vu": k[2], "chi_dinh": chi_dinh[k], "thuc_hien": lam[k]}
        for k in sorted(
            {*chi_dinh, *lam}, key=lambda k: (k[0] is None, k[1], k[0] or "", k[2])
        )
    ]


__all__ = ["theo_bac_si_ca", "theo_bac_si_dich_vu"]
