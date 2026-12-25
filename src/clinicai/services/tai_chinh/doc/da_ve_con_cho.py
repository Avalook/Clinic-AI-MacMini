"""Q4 — "Dịch vụ đã về còn chờ" (chặng 5, Tuyền chốt 22/12/2026).

MỘT câu hỏi, MỘT hàm (``dich_vu_da_ve_con_cho``): dịch vụ ĐÃ THU (còn tiền đã thu
trừ đã hoàn) mà lượt đã về (``sql_luot_da_ve``) vẫn chờ / đã xếp / đang làm. Bảng
hoá đơn (``danh_sach_hoa_don_service._chua_lam``) gọi hàm này — không còn câu SQL
thứ hai.

Màn Việc tồn bày ba nút mỗi dòng (máy chủ trả cờ, màn chỉ vẽ):

- [Đã làm — quên bấm] → dẫn sang đúng màn phòng (``phong_href``); phòng tự bấm Bắt
  đầu → Xong để đúng người làm, đúng trừ vật tư. Không có lệnh mới. Phòng không còn
  thẻ của khách thì KHÔNG có nút, có câu ``ly_do_khong_bam`` thay vào.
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
from clinicai.services.khach_trong_phong import the_o_phong_sql
from clinicai.services.lenh_kham_core import ma_uuid
from clinicai.services.luot_kham_chung import (
    CHE_DO_KET_QUA_SQL,
    DA_CO_KET_QUA_SQL,
    PHIEU_KET_QUA_XONG_SQL,
)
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
_NGAY_LUOT = (
    "(coalesce(v.checked_in_at, v.created_at) AT TIME ZONE 'Asia/Ho_Chi_Minh')::date"
)
_SQL = f"""
SELECT o.id::text AS order_id, o.visit_id::text AS visit_id, o.service_name AS ten_dv,
       o.exec_status, o.room_id::text AS room_id, r.name AS phong,
       coalesce(v.closed_at, o.updated_at) AS luc, v.closed_at AS luot_dong_luc,
       p.clinic_patient_id::text AS patient_id, p.full_name AS ten,
       {_NGAY_LUOT} AS ngay_luot,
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
#: Phiếu đã Hoàn tất chỉ là kết quả khi dịch vụ ra kết quả ngay tại phòng. Phiếu lấy
#: mẫu gửi đi, hay việc làm bên ngoài (cần tệp đã xác nhận), thì chưa.
_SQL_KET_QUA = f"""
SELECT o.id::text AS order_id,
       ({DA_CO_KET_QUA_SQL}
        OR (NOT coalesce(nd.lam_ben_ngoai, false)
            AND {PHIEU_KET_QUA_XONG_SQL}
            AND {CHE_DO_KET_QUA_SQL} = 'INLINE')) AS da_co_ket_qua,
       o.doi_tac_cho_tai_lieu_luc IS NOT NULL AS doi_tac_nhan_mau
  FROM public.service_order o
  LEFT JOIN public.node_definition nd
    ON nd.clinic_id = o.clinic_id AND nd.code = o.node_code
 WHERE o.clinic_id = $1::uuid AND o.id = ANY($2::uuid[])
"""
_SQL_THE_O_PHONG = the_o_phong_sql(_NGAY_LUOT)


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


async def _kem_co_cho_man(
    conn: asyncpg.Connection, clinic_id: str, rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Thêm cờ mà riêng Việc tồn cần (phòng còn thẻ không, đã có kết quả chưa). Tách
    khỏi ``_SQL`` để bảng hoá đơn, vốn dùng chung danh sách, không phải tính."""
    if not rows:
        return []
    ids = [r["order_id"] for r in rows]
    the = {r["order_id"]: r for r in await conn.fetch(_SQL_THE_O_PHONG, clinic_id, ids)}
    ket_qua = {
        r["order_id"]: dict(r) for r in await conn.fetch(_SQL_KET_QUA, clinic_id, ids)
    }
    out = []
    for r in rows:
        t = the.get(r["order_id"])
        co = {
            "phong_con_the": bool(t and t["con_the"]),
            "mai_con_the": bool(t and t["mai_con_the"]),
        }
        out.append({**r, **ket_qua[r["order_id"]], **co})
    return out


async def co_quyen_xu_ly(conn: asyncpg.Connection, identity: StaffIdentity) -> bool:
    """Ai được bấm ba nút: người thu tiền dịch vụ hoặc người chỉ định (Q1)."""
    return await can(conn, identity, QUYEN_THU_DV) or await can(
        conn, identity, QUYEN_CHI_DINH
    )


def _cho_bam_bu(r: dict[str, Any]) -> tuple[str | None, str | None]:
    """(link sang phòng, None) khi mở phòng ra có thẻ của khách; không thì (None, câu
    vì sao) (thuần)."""
    if not r["room_id"]:
        return None, "Chưa phòng nào nhận dịch vụ này nên chưa có chỗ bấm “Đã làm”."
    if r["phong_con_the"]:
        # Đúng ngày của lượt và đúng dịch vụ.
        ngay = r["ngay_luot"].isoformat()
        return f"/phong/{r['room_id']}?ngay={ngay}&chi_dinh={r['order_id']}", None
    if r["mai_con_the"]:
        return None, (
            "Khách về hôm nay nên phòng không còn thấy khách. Mở lại lượt khám ở"
            " Tiếp đón khách rồi phòng bấm, hoặc chờ sang ngày mai."
        )
    return None, "Phòng không còn thấy khách này nên chưa có chỗ bấm “Đã làm”."


def _dau_ket_qua(r: dict[str, Any]) -> str | None:
    """Dấu cạnh tên dịch vụ: người bấm "Khách không làm" phải biết món này đã có
    kết quả, hoặc mẫu đã ở chỗ đối tác (thuần)."""
    if r["da_co_ket_qua"]:
        return "đã có kết quả"
    return "đối tác đã nhận mẫu" if r["doi_tac_nhan_mau"] else None


def _dong_cho_man(r: dict[str, Any], co_quyen: bool) -> dict[str, Any]:
    """Một dòng + cờ cho màn (thuần)."""
    dang_lam = r["exec_status"] == "in_progress"
    phong_href, ly_do_khong_bam = _cho_bam_bu(r)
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
        "phong_href": phong_href,
        "ly_do_khong_bam": ly_do_khong_bam,
        "dau_ket_qua": _dau_ket_qua(r),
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
        cid = identity.clinic_id
        rows = await dich_vu_da_ve_con_cho(conn, cid, co_so=cs) if xem else []
        rows = await _kem_co_cho_man(conn, cid, rows)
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
