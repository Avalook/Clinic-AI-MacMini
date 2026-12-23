"""Việc tiền còn chờ hiện tại; độc lập với khoảng ngày của báo cáo thu."""

from __future__ import annotations

from typing import Any

import asyncpg

from clinicai.core.clock import now_vn
from clinicai.services.co_so_bao_cao import sql_loc_ton
from clinicai.services.cong_no_service import doc_khach_con_no
from clinicai.services.tai_chinh.doc.nghia_vu import vi_luot_mo

_TRAN = 100
_JOIN = """
 LEFT JOIN public.visit v ON v.visit_id = t.visit_id AND v.clinic_id = t.clinic_id
 LEFT JOIN public.appointment a ON a.id = v.appointment_id AND a.clinic_id = v.clinic_id
 LEFT JOIN public.patient p
   ON p.clinic_patient_id = v.clinic_patient_id AND p.clinic_id = v.clinic_id
"""
# Việc CÒN CHỜ (tính tới hiện tại): không chọn cơ sở → bỏ cơ sở đã ngừng hoạt động
# (14/10/2026); chọn đúng cơ sở ngừng thì vẫn thấy. Sổ / hoá đơn không đổi.
_CO_SO_LUOT = "coalesce(v.location_id, a.location_id)"
_LOC = f"""
 t.clinic_id = $1::uuid AND {sql_loc_ton("$2", _CO_SO_LUOT)}
 AND ($3::text IS NULL OR t.kind = $3)
"""


def _gom(rows: list[dict[str, Any]], *, pham_vi_loai: str) -> dict[str, Any]:
    """Tổng tính trước khi cắt chi tiết, không làm mất số tiền ở danh sách dài."""
    return {
        "so_phieu": len(rows),
        "so_tien": sum(int(r["so_tien"]) for r in rows),
        "ds": rows[:_TRAN],
        "bi_cat": len(rows) > _TRAN,
        "pham_vi_loai": pham_vi_loai,
    }


async def _cho(
    conn: asyncpg.Connection,
    cid: str,
    cs: str | None,
    loai: str | None,
    *,
    hoan: bool,
) -> dict[str, Any]:
    table, key, status = (
        ("payment_refund", "refund_id", "PENDING")
        if hoan
        else ("payment_cycle", "payment_cycle_id", "PENDING_VERIFICATION")
    )
    # Các tên bảng/cột và trạng thái đều cố định nội bộ; tham số người dùng
    # chỉ đi qua bind parameters.
    rows = await conn.fetch(
        f"""SELECT t.{key}::text AS id, t.visit_id::text AS visit_id,
                   t.amount AS so_tien, t.kind AS loai_tien, t.created_at AS luc,
                   p.full_name AS khach, p.patient_code AS ma_bn
              FROM public.{table} t {_JOIN}
             WHERE {_LOC} AND t.status = '{status}'
             ORDER BY t.created_at, t.{key}""",
        cid,
        cs,
        loai,
    )
    ds = [
        {
            **dict(r),
            "so_tien": int(r["so_tien"]),
            "luc": r["luc"].isoformat() if r["luc"] else None,
        }
        for r in rows
    ]
    return _gom(ds, pham_vi_loai=loai or "dich_vu_va_thuoc")


async def _thua(
    conn: asyncpg.Connection,
    cid: str,
    cs: str | None,
    loai: str | None,
) -> dict[str, Any]:
    # Tiền thừa còn trong VÍ khách theo lượt (sổ nghĩa vụ — 3d bỏ "giữ lại"),
    # cùng một truy vấn với quầy thu và việc tồn ở /hoa-don.
    rows = [] if loai == "thuoc" else await vi_luot_mo(conn, cid, cs)
    ds = [
        {
            "id": r["visit_id"],
            "visit_id": r["visit_id"],
            "khach": r["ten"],
            "ma_bn": r["ma_bn"],
            "so_tien": r["so_tien"],
            "luc": r["luot_tao_luc"].isoformat() if r["luot_tao_luc"] else None,
        }
        for r in sorted(rows, key=lambda r: (r["luot_tao_luc"], r["visit_id"]))
    ]
    kq = _gom(ds, pham_vi_loai="dich_vu")
    return {**kq, "so_luot": kq["so_phieu"]}


async def doc_viec_tien(
    conn: asyncpg.Connection,
    clinic_id: str,
    *,
    co_so: str | None,
    loai: str | None,
    con_no: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Các khoản còn chờ của phòng khám/cơ sở, không phải ảnh chụp ngày cũ.

    Lần thu chia TM+CK chờ xác minh được đếm toàn phiếu, không chỉ phần CK.
    Công nợ đã ghi nhận có cả hai loại; không giả phân bổ tiền nợ theo quầy.
    """
    no = (
        con_no
        if con_no is not None
        else await doc_khach_con_no(
            conn,
            clinic_id,
            location_id=co_so,
        )
    )
    return {
        "tinh_den": now_vn().isoformat(),
        "pham_vi": "Các khoản còn chờ tính đến hiện tại, không theo ngày hoặc ca",
        "cho_xac_minh": await _cho(conn, clinic_id, co_so, loai, hoan=False),
        "hoan_cho": await _cho(conn, clinic_id, co_so, loai, hoan=True),
        "tien_thua": await _thua(conn, clinic_id, co_so, loai),
        "khach_con_no": {**no, "pham_vi_loai": "dich_vu_va_thuoc"},
    }
