"""Q4 — "Dịch vụ đã về còn chờ" (chặng 5, Tuyền chốt 22/12/2026).

MỘT câu hỏi, MỘT hàm (``dich_vu_da_ve_con_cho``): dịch vụ ĐÃ THU (còn tiền đã thu
trừ đã hoàn) mà lượt đã về (``sql_luot_da_ve``) vẫn chờ / đã xếp / đang làm. Bảng
hoá đơn (``danh_sach_hoa_don_service._chua_lam``) gọi hàm này — không còn câu SQL
thứ hai.

Màn Việc tồn bày ba nút mỗi dòng (máy chủ trả cờ, màn chỉ vẽ):

- [Đã làm — quên bấm] → dẫn sang đúng màn phòng (``phong_href``); phòng tự bấm Bắt
  đầu → Xong để đúng người làm, đúng trừ vật tư. Không có lệnh mới.
- [Làm đợt sau] → ``ghi/hen_lam_dot_sau.py``: dòng đã hẹn rời nhóm chờ, sang nhóm
  "đã hẹn" (có [Bỏ hẹn]).
- [Khách không làm] → lệnh bỏ chỉ định của quầy (Q1, tiền vào ví).
"""

from __future__ import annotations

from typing import Any

import asyncpg

from clinicai.api.exceptions import ValidationError
from clinicai.api.identity import ClinicRole, StaffIdentity
from clinicai.core.clock import iso
from clinicai.permissions.can import can
from clinicai.services.co_so_bao_cao import sql_loc_ton
from clinicai.services.hoan_tac_service import tien_da_thu_cua_chi_dinh
from clinicai.services.lenh_kham_core import ma_uuid
from clinicai.services.tai_chinh.doc.nghia_vu import sql_luot_da_ve
from clinicai.services.tai_chinh.ghi.khach_khong_lam import (
    QUYEN_CHI_DINH,
    QUYEN_THU_DV,
)

#: Như bảng hoá đơn cũ: chỉ xét chỉ định 90 ngày gần nhất (dữ liệu trước khi quầy
#: có nút xử lý không kéo dài danh sách mãi).
SO_NGAY_XET = 90
QUYEN_XEM_TAI_CHINH = "accounting.finance.full"

_CO_SO = "coalesce(v.location_id, a.location_id)"
_SQL = f"""
SELECT o.id::text AS order_id, o.visit_id::text AS visit_id, o.service_name AS ten_dv,
       o.exec_status, o.room_id::text AS room_id, r.name AS phong,
       coalesce(v.closed_at, o.updated_at) AS luc, v.closed_at AS luot_dong_luc,
       p.clinic_patient_id::text AS patient_id, p.full_name AS ten,
       (coalesce(v.checked_in_at, v.created_at)
        AT TIME ZONE 'Asia/Ho_Chi_Minh')::date AS ngay_luot,
       p.patient_code AS ma_bn, h.id::text AS hen_id, h.luc AS hen_luc,
       h.ghi_chu AS hen_ghi_chu
  FROM public.service_order o
  JOIN public.visit v ON v.clinic_id = o.clinic_id AND v.visit_id = o.visit_id
  LEFT JOIN public.appointment a
    ON a.id = v.appointment_id AND a.clinic_id = v.clinic_id
  LEFT JOIN public.patient p
    ON p.clinic_patient_id = v.clinic_patient_id AND p.clinic_id = v.clinic_id
  LEFT JOIN public.clinic_room r ON r.id = o.room_id AND r.clinic_id = o.clinic_id
  LEFT JOIN public.hen_lam_dot_sau h
    ON h.clinic_id = o.clinic_id AND h.service_order_id = o.id AND h.bo_luc IS NULL
 WHERE o.clinic_id = $1::uuid
   AND o.exec_status IN ('authorized', 'assigned', 'in_progress')
   AND o.selection_status IS DISTINCT FROM 'NOT_SELECTED'
   AND {sql_luot_da_ve("v")}
   AND o.created_at >= now() - make_interval(days => {SO_NGAY_XET})
   -- Hoá đơn của kỳ (lịch sử) gắn theo lượt → không bỏ cơ sở ngừng; Việc tồn thì bỏ.
   AND ($3::bool OR {sql_loc_ton("$2", _CO_SO)})
   AND ($3::bool IS FALSE OR $2::uuid IS NULL OR {_CO_SO} = $2::uuid)
   AND ($4::text[] IS NULL OR o.visit_id::text = ANY($4::text[]))
 ORDER BY luc, o.id
"""


async def dich_vu_da_ve_con_cho(
    conn: asyncpg.Connection,
    clinic_id: str,
    *,
    co_so: str | None = None,
    visit_ids: list[str] | None = None,
    ca_co_so_ngung: bool = False,
) -> list[dict[str, Any]]:
    """Dịch vụ đã thu, lượt đã về, chưa làm xong — kèm ``so_tien`` (đã thu − đã
    hoàn của đúng chỉ định) và ``hen_id`` (khác None = đã hẹn làm đợt sau; tiền vẫn
    đang giữ cho khách). ``ca_co_so_ngung``: không bỏ cơ sở đã ngừng (bảng hoá đơn
    của kỳ là lịch sử)."""
    rows = [
        dict(r)
        for r in await conn.fetch(_SQL, clinic_id, co_so, ca_co_so_ngung, visit_ids)
    ]
    tien = await tien_da_thu_cua_chi_dinh(
        conn, clinic_id, [r["order_id"] for r in rows]
    )
    out = []
    for r in rows:
        t = tien.get(r["order_id"])
        con = max(int(t["da_thu"]) - int(t["da_hoan"]), 0) if t else 0
        if con > 0:
            out.append({**r, "so_tien": con})
    return out


async def co_quyen_xu_ly(conn: asyncpg.Connection, identity: StaffIdentity) -> bool:
    """Ai được bấm ba nút: người thu tiền dịch vụ hoặc người chỉ định (Q1)."""
    return await can(conn, identity, QUYEN_THU_DV) or await can(
        conn, identity, QUYEN_CHI_DINH
    )


def _dong_cho_man(r: dict[str, Any], co_quyen: bool) -> dict[str, Any]:
    """Một dòng + cờ cho màn (thuần)."""
    dang_lam = r["exec_status"] == "in_progress"
    return {
        "order_id": r["order_id"],
        "visit_id": r["visit_id"],
        "patient_id": r["patient_id"],
        "ten": r["ten"],
        "ma_bn": r["ma_bn"],
        "ten_dv": r["ten_dv"],
        "so_tien": r["so_tien"],
        "luc": iso(r["luc"]),
        "phong": r["phong"],
        "dang_lam": dang_lam,
        "luot_da_dong": r["luot_dong_luc"] is not None,
        # Phòng tự bấm Bắt đầu → Xong, mở đúng ngày của lượt và đúng dịch vụ; chưa
        # xếp phòng thì mở danh sách phòng.
        "phong_href": (
            f"/phong/{r['room_id']}?ngay={r['ngay_luot'].isoformat()}"
            f"&chi_dinh={r['order_id']}"
            if r["room_id"]
            else "/phong"
        ),
        "hen_id": r["hen_id"],
        "hen_luc": iso(r["hen_luc"]) if r["hen_luc"] else None,
        "hen_ghi_chu": r["hen_ghi_chu"],
        "co_the_hen": co_quyen and r["hen_id"] is None,
        "co_the_bo_hen": co_quyen and r["hen_id"] is not None,
        # Đang làm dở ở phòng thì phòng phải huỷ bắt đầu trước (luật bỏ chỉ định).
        "co_the_bo": co_quyen and not dang_lam,
    }


async def da_ve_con_cho(
    pool: asyncpg.Pool, identity: StaffIdentity, *, co_so: object = None
) -> dict[str, Any]:
    """Cho Việc tồn: ``dong`` (còn chờ xử lý) + ``da_hen`` (đã hẹn làm đợt sau).
    Cơ sở rác → coi như không chọn (không ném)."""
    try:
        cs = ma_uuid(co_so, "") if co_so else None
    except ValidationError:
        cs = None
    async with pool.acquire() as conn:
        co_quyen = await co_quyen_xu_ly(conn, identity)
        # Tên khách + tiền của mọi ngày: chỉ người xử lý được, hoặc người xem tài
        # chính đầy đủ (Quản lý, kế toán). Người khác: danh sách rỗng.
        xem = (
            co_quyen
            or identity.co_vai([ClinicRole.MANAGEMENT])
            or await can(conn, identity, QUYEN_XEM_TAI_CHINH)
        )
        rows = (
            await dich_vu_da_ve_con_cho(conn, identity.clinic_id, co_so=cs)
            if xem
            else []
        )
    cho = [_dong_cho_man(r, co_quyen) for r in rows if r["hen_id"] is None]
    return {
        "duoc_xem": bool(xem),
        "co_quyen": co_quyen,
        "tong": sum(r["so_tien"] for r in cho),
        "dong": cho,
        "da_hen": [_dong_cho_man(r, co_quyen) for r in rows if r["hen_id"]],
    }


__all__ = [
    "SO_NGAY_XET",
    "co_quyen_xu_ly",
    "da_ve_con_cho",
    "dich_vu_da_ve_con_cho",
]
