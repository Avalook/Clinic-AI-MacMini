"""Báo cáo vận hành của một ngày: trước ca, trong ca, từng bác sĩ, trả kết quả.

Đọc một lần trong một ảnh chụp rồi xếp hàng bằng ``xep_hang``. Chỉ đếm khách đến khám
(bỏ lượt bán lẻ, bỏ lượt lễ tân đã hoàn tác check-in).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from typing import Any

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import CLINIC_TZ, doc_ngay_xem, hom_nay_vn
from clinicai.core.shifts import CAC_CA, NHAN_CA
from clinicai.services.bac_si_ky import sql_join_bac_si_ky_luot
from clinicai.services.co_so_bao_cao import doc_co_so
from clinicai.services.gio_ca_theo_ngay import ca_cua_gio, settings_ca_ngay
from clinicai.services.van_hanh.bac_si import theo_bac_si_ca, theo_bac_si_dich_vu
from clinicai.services.van_hanh.tra_ket_qua import khach_xet_nghiem
from clinicai.services.van_hanh.xep_hang import (
    COT,
    TRA_KET_QUA,
    TRONG_CA,
    TRUOC_CA,
    Hang,
    dem,
    hang_cua_lich,
    hang_cua_luot,
    nhom_benh_cua,
)

#: Lượt có thật: đã check-in, không bán lẻ, không bị lễ tân hoàn tác check-in.
LUOT_THAT_SQL = (
    "v.checked_in_at IS NOT NULL AND NOT coalesce(v.ban_le, false)"
    " AND NOT (v.status = 'INCOMPLETE'"
    " AND coalesce(v.incomplete_reason, '') LIKE 'Lễ tân hoàn tác check-in%')"
)

#: $1 clinic · $2,$3 đầu – cuối ngày · $4 cơ sở. Lịch lễ tân tạo lúc khách vãng lai tới
#: (``is_walkin``) không phải lịch hẹn. Lịch đã dời ngày vẫn thuộc ngày cũ của nó.
_LICH_SQL = f"""
SELECT a.id::text AS id, a.status, a.slot_start AS luc, st.code AS loai_ma,
       st.name AS loai, p.full_name AS ten_khach, p.patient_code AS ma_bn,
       bs.full_name AS bac_si, a.slot_start NOT BETWEEN $2 AND $3 AS da_doi_ngay,
       (a.lich_truoc_id IS NOT NULL OR a.hen_tu_visit_id IS NOT NULL) AS bac_si_hen,
       EXISTS (SELECT 1 FROM public.visit v
                WHERE v.clinic_id = a.clinic_id
                  AND v.clinic_patient_id = a.clinic_patient_id
                  AND v.checked_in_at < $2 AND {LUOT_THAT_SQL}) AS khach_cu,
       EXISTS (SELECT 1 FROM public.visit v
                WHERE v.clinic_id = a.clinic_id AND v.appointment_id = a.id
                  AND {LUOT_THAT_SQL}) AS da_den,
       (SELECT t.ket_qua FROM public.tuong_tac_cskh t
         WHERE t.clinic_id = a.clinic_id AND t.appointment_id = a.id
           AND t.loai IN ('XAC_NHAN_LICH', 'NHAC_HEN') AND t.huy_luc IS NULL
           AND t.ket_qua <> 'BO_QUA'
         ORDER BY t.xay_ra_luc DESC LIMIT 1) AS ket_qua_goi
  FROM public.appointment a
  LEFT JOIN public.service_type st ON st.id = a.service_type_id
  LEFT JOIN public.staff bs ON bs.id = a.doctor_id
  LEFT JOIN public.patient p
    ON p.clinic_patient_id = a.clinic_patient_id AND p.clinic_id = a.clinic_id
 WHERE a.clinic_id = $1::uuid AND NOT coalesce(a.is_walkin, false)
   AND ($4::uuid IS NULL OR a.location_id = $4::uuid)
   AND a.id IN (
       SELECT x.id FROM public.appointment x
        WHERE x.clinic_id = $1::uuid AND x.slot_start BETWEEN $2 AND $3
       UNION
       SELECT d.appointment_id FROM public.appointment_doi_lich d
        WHERE d.clinic_id = $1::uuid AND d.tu_bat_dau BETWEEN $2 AND $3)
 ORDER BY a.slot_start
"""

_LUOT_SQL = f"""
SELECT v.visit_id::text AS id, v.status, v.checked_in_at AS luc,
       coalesce(sv.code, sa.code) AS loai_ma, coalesce(sv.name, sa.name) AS loai,
       coalesce(sv.nhom, sa.nhom) = 'DIEU_TRI' AS dieu_tri,
       p.full_name AS ten_khach, p.patient_code AS ma_bn,
       bsky.id::text AS bac_si_id, bsky.full_name AS bac_si,
       (a.id IS NOT NULL AND NOT coalesce(a.is_walkin, false)) AS co_hen,
       coalesce(v.exam_completed_at, v.finalized_at, v.closed_at) IS NOT NULL
           AS kham_xong
  FROM public.visit v
  LEFT JOIN public.appointment a
    ON a.id = v.appointment_id AND a.clinic_id = v.clinic_id
  LEFT JOIN public.service_type sv ON sv.id = v.service_type_id
  LEFT JOIN public.service_type sa ON sa.id = a.service_type_id
  LEFT JOIN public.patient p
    ON p.clinic_patient_id = v.clinic_patient_id AND p.clinic_id = v.clinic_id
  {sql_join_bac_si_ky_luot("v", "bsky")}
 WHERE v.clinic_id = $1::uuid AND {LUOT_THAT_SQL}
   AND (v.checked_in_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date = $2::date
   AND ($3::uuid IS NULL OR coalesce(v.location_id, a.location_id) = $3::uuid)
 ORDER BY v.checked_in_at
"""

_HANG_CA = tuple(Hang(f"ca_{ca}", f"Ca {NHAN_CA[ca].lower()}", 1) for ca in CAC_CA)

Muc = dict[str, Any]


async def _doc_lich(
    conn: asyncpg.Connection, cid: str, ngay: date, cs: str | None
) -> list[Muc]:
    dau = datetime.combine(ngay, time.min, CLINIC_TZ)
    cuoi = dau + timedelta(days=1, microseconds=-1)
    rows = await conn.fetch(_LICH_SQL, cid, dau, cuoi, cs)
    hom_nay = hom_nay_vn()
    return [_muc(r, hang_cua_lich({**dict(r), "ngay": ngay}, hom_nay)) for r in rows]


async def _doc_luot(
    conn: asyncpg.Connection, cid: str, ngay: date, cs: str | None
) -> list[Muc]:
    gio_ca = await settings_ca_ngay(conn, cid, ngay)
    ra = []
    for r in await conn.fetch(_LUOT_SQL, cid, ngay, cs):
        luot = {**dict(r), "ca": ca_cua_gio(r["luc"], gio_ca)}
        ra.append({**luot, **_muc(r, hang_cua_luot(luot))})
    return ra


def _muc(r: Mapping[str, Any], hang: frozenset[str]) -> Muc:
    giu = ("id", "luc", "loai", "ten_khach", "ma_bn", "bac_si")
    return {**{k: r[k] for k in giu}, "cot": nhom_benh_cua(r["loai_ma"]), "hang": hang}


def _dem(hang: tuple[Hang, ...], muc: list[Muc]) -> list[dict[str, Any]]:
    return dem(hang, ((m["hang"], m["cot"]) for m in muc))


async def bao_cao_van_hanh(
    pool: asyncpg.Pool, identity: StaffIdentity, *, ngay: str | None, co_so: str | None
) -> dict[str, Any]:
    """Cả bốn bảng của một ngày. Ngày rác → hôm nay; cơ sở rác → số 0."""
    d, cs = doc_ngay_xem(ngay) or hom_nay_vn(), doc_co_so(co_so)
    cid = identity.clinic_id
    async with (
        pool.acquire() as conn,
        conn.transaction(isolation="repeatable_read", readonly=True),
    ):
        lich = await _doc_lich(conn, cid, d, cs)
        luot = await _doc_luot(conn, cid, d, cs)
        dich_vu = await theo_bac_si_dich_vu(conn, cid, d, cs, luot)
        ngay_kham, xn = await khach_xet_nghiem(conn, cid, d, cs)
    return {
        "ngay": d,
        "cot": [{"ma": ma, "ten": ten} for ma, ten in COT],
        "truoc_ca": _dem(TRUOC_CA, lich),
        "trong_ca": _dem(TRONG_CA, [*luot, *lich]),
        "theo_ca": _dem(_HANG_CA, luot),
        "bac_si_ca": theo_bac_si_ca(luot),
        "bac_si_dich_vu": dich_vu,
        "ngay_kham_truoc": ngay_kham,
        "tra_ket_qua": _dem(TRA_KET_QUA, xn),
    }


async def khach_cua_o(
    pool: asyncpg.Pool,
    identity: StaffIdentity,
    *,
    ngay: str | None,
    co_so: str | None,
    hang: str,
    cot: str | None,
) -> list[dict[str, Any]]:
    """Khách đứng sau một con số của báo cáo. Hàng / cột lạ → danh sách rỗng."""
    d, cs = doc_ngay_xem(ngay) or hom_nay_vn(), doc_co_so(co_so)
    cid = identity.clinic_id
    async with (
        pool.acquire() as conn,
        conn.transaction(isolation="repeatable_read", readonly=True),
    ):
        if any(h.ma == hang for h in TRA_KET_QUA):
            _, muc = await khach_xet_nghiem(conn, cid, d, cs)
        else:
            muc = await _doc_luot(conn, cid, d, cs) + await _doc_lich(conn, cid, d, cs)
    giu = ("id", "luc", "loai", "ten_khach", "ma_bn", "bac_si")
    return [
        {**{k: m[k] for k in giu}, "ghi_chu": m.get("ghi_chu")}
        for m in muc
        if hang in m["hang"] and (not cot or m["cot"] == cot)
    ]


__all__ = ["bao_cao_van_hanh", "khach_cua_o"]
