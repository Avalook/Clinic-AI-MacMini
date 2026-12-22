"""Dịch vụ khách ĐÃ CHỐT — hai chỉ số không phải doanh thu (tài liệu nghiệp vụ mục 4).

- **Giá trị dịch vụ chốt mới** (theo kỳ): tổng giá sau giảm của chỉ định khách chốt
  trong kỳ. Đếm VIỆC CHỐT, nên dịch vụ chốt rồi huỷ sau vẫn nằm trong kỳ nó được chốt
  (mỗi dòng có ``tinh_trang`` để thấy).
- **Đã chốt, chưa thực hiện** (số BÂY GIỜ, không theo kỳ): chỉ định đang chốt, chưa làm
  xong, chưa huỷ.

GIỜ CHỐT: ``service_order`` không có cột nào ghi giờ khách chốt. Lấy từ nhật ký
``event_log`` — mọi đường đặt ``selection_status = 'SELECTED'`` đều ghi vào đó:

- ``service_selection.confirmed``: chỉ định vừa nằm trong ``changed_order_ids`` vừa
  nằm trong ``selected_order_ids`` = lần này mới thành "chọn";
- ``service_order.desk_added``: tick thêm tại quầy / tiếp đón, chốt ngay lúc tick.

Chốt → bỏ → chốt lại thì lấy lần CUỐI, nên mỗi chỉ định thuộc đúng một kỳ. Không có sự
kiện nào (dữ liệu trước khi có nhật ký, buổi liệu trình tạo sẵn) → giờ tạo chỉ định.

GIÁ SAU GIẢM dùng lại luật của sổ doanh thu (``gia_tri``): đã thu thì theo tiền hoá đơn
(kể cả phần còn thiếu), chưa thu thì giá niêm yết. Đối tác tự thu: không phải tiền
phòng khám → không tính. Chưa có giá → đếm riêng ``so_chua_gia``. Phụ thu đi kèm không
tính (định nghĩa chỉ nói chỉ định dịch vụ).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

import asyncpg

from clinicai.core.tran import canh_bao_neu_day
from clinicai.services.bill_service import _GIA_CHI_DINH, EXTERNAL, giai_gia
from clinicai.services.dich_vu_ten import ten_hien_hanh_theo_ma
from clinicai.services.tai_chinh.gia_tri import _TIEN_SQL, DongNguon, gia_tri
from clinicai.services.tai_chinh.thu_mot_phan import con_thieu_theo_nguon

#: Trần số dòng trả về màn (tổng tiền vẫn tính đủ mọi dòng).
TRAN_DONG = 300

_COT = """
SELECT o.id::text AS id, o.visit_id::text AS visit_id,
       o.service_code, o.service_name,
       v.clinic_patient_id::text AS khach_id, p.full_name AS ten_khach,
       p.patient_code AS ma_khach,
       o.exec_status IN ('cancelled', 'not_performed')
           OR coalesce(o.execution_status, '')
              IN ('CANCELLED', 'NOT_PERFORMED') AS chet,
       o.exec_status = 'performed'
           OR coalesce(o.execution_status, '') = 'COMPLETED' AS xong,
"""
_TU = """
  FROM public.service_order o
  JOIN public.visit v ON v.clinic_id = o.clinic_id AND v.visit_id = o.visit_id
  LEFT JOIN public.patient p
    ON p.clinic_id = v.clinic_id AND p.clinic_patient_id = v.clinic_patient_id
"""

_CHOT_MOI_SQL = f"""
WITH viec AS (
    SELECT x.id, e.occurred_at AS luc
      FROM public.event_log e
     CROSS JOIN LATERAL jsonb_array_elements_text(
           CASE WHEN jsonb_typeof(e.payload->'changed_order_ids') = 'array'
                THEN e.payload->'changed_order_ids' ELSE '[]'::jsonb END) AS x(id)
     WHERE e.clinic_id = $1::uuid AND e.event_type = 'service_selection.confirmed'
       AND e.occurred_at >= $2 AND e.payload->'selected_order_ids' ? x.id
    UNION ALL
    SELECT e.payload->>'order_id', e.occurred_at
      FROM public.event_log e
     WHERE e.clinic_id = $1::uuid AND e.event_type = 'service_order.desk_added'
       AND e.occurred_at >= $2
), moc AS (
    SELECT id, max(luc) AS luc FROM viec WHERE id IS NOT NULL GROUP BY id
)
{_COT} coalesce(m.luc, o.created_at) AS luc
{_TU}
  LEFT JOIN moc m ON m.id = o.id::text
 WHERE o.clinic_id = $1::uuid AND o.selection_status = 'SELECTED'
   AND o.exec_status <> 'draft'
   AND coalesce(m.luc, o.created_at) >= $2 AND coalesce(m.luc, o.created_at) < $3
 ORDER BY luc DESC, o.id
"""

_CHUA_LAM_SQL = f"""
{_COT} o.created_at AS luc
{_TU}
 WHERE o.clinic_id = $1::uuid AND o.selection_status = 'SELECTED'
   AND o.exec_status NOT IN ('draft', 'cancelled', 'not_performed', 'performed')
   AND coalesce(o.execution_status, 'PENDING')
       NOT IN ('COMPLETED', 'CANCELLED', 'NOT_PERFORMED')
 ORDER BY o.created_at DESC, o.id
"""

#: Chỉ định đã huỷ: tiền hoàn cho khách là TRẢ LẠI, không phải giảm giá — nên lấy giá
#: sau giảm ghi trên dòng hoá đơn gốc (đã trả + còn thiếu), không trừ hoàn.
_GIA_LUC_THU_SQL = """
SELECT bl.source_id AS id, sum(bl.line_total + bl.con_no) AS gia
  FROM public.payment_bill_line bl
  JOIN public.payment_cycle pc
    ON pc.clinic_id = bl.clinic_id AND pc.payment_cycle_id = bl.payment_cycle_id
 WHERE bl.clinic_id = $1::uuid AND bl.source_type = 'service_order'
   AND bl.source_id = ANY($2::text[]) AND bl.billing_owner = 'CLINIC'
   AND bl.tra_cho IS NULL AND pc.status IN ('PAID', 'PENDING_VERIFICATION')
 GROUP BY bl.source_id
"""


def gia_sau_giam(
    r: Mapping[str, Any],
    bang_gia: Mapping[str, Any] | None,
    tien: Mapping[str, Any] | None,
    con_thieu: int,
    gia_luc_thu: int | None,
) -> tuple[bool, int | None]:
    """(của phòng khám?, giá sau giảm) của một chỉ định. Giá ``None`` = chưa có giá.
    Thuần."""
    if r["chet"] and gia_luc_thu is not None:
        return True, gia_luc_thu
    ben, don_gia, _ = giai_gia(
        bang_gia["gia"] if bang_gia else (), bang_gia["ben_thu"] if bang_gia else ()
    )
    t = tien or {}
    da_thu = bool(t.get("da_thu"))
    if not da_thu and ben == EXTERNAL:
        return False, None
    cu = t.get("gia_cu")
    if not da_thu and don_gia is None and cu is None:
        return True, None
    d = DongNguon(
        "service_order",
        str(r["id"]),
        str(r["visit_id"]),
        "DICH_VU",
        ghi_nhan=True,  # câu hỏi là "đáng giá bao nhiêu", không phải "đã ghi nhận chưa"
        da_thu=da_thu,
        tien_thu=int(t.get("tien_thu") or 0),
        con_thieu=con_thieu,
        gia_cu=None if cu is None else int(cu),
    )
    return True, gia_tri(d, None if don_gia is None else int(don_gia))


def _tinh_trang(r: Mapping[str, Any]) -> str:
    if r["chet"]:
        return "Đã huỷ / không làm"
    return "Đã làm xong" if r["xong"] else "Chưa làm xong"


async def _them_gia(
    conn: asyncpg.Connection, clinic_id: str, rows: Sequence[Mapping[str, Any]]
) -> list[tuple[Mapping[str, Any], int | None]]:
    """Ghép giá sau giảm vào từng chỉ định; bỏ dòng đối tác tự thu."""
    ids = [str(r["id"]) for r in rows]
    luot = sorted({str(r["visit_id"]) for r in rows})
    if not ids:
        return []
    bang_gia = {
        str(g["id"]): g
        for g in await conn.fetch(
            _GIA_CHI_DINH.format(dieu_kien="o.id::text = ANY($3::text[])"),
            clinic_id,
            luot,
            ids,
        )
    }
    tien = {
        str(t["source_id"]): t
        for t in await conn.fetch(_TIEN_SQL, clinic_id, [], ids)
        if t["source_type"] == "service_order"
    }
    thieu = await con_thieu_theo_nguon(conn, clinic_id, luot)
    chet = [str(r["id"]) for r in rows if r["chet"]]
    luc_thu = {
        str(g["id"]): int(g["gia"])
        for g in await conn.fetch(_GIA_LUC_THU_SQL, clinic_id, chet)
    }
    out: list[tuple[Mapping[str, Any], int | None]] = []
    for r in rows:
        k = str(r["id"])
        cua_minh, gia = gia_sau_giam(
            r,
            bang_gia.get(k),
            tien.get(k),
            thieu.get(("service_order", k), 0),
            luc_thu.get(k),
        )
        if cua_minh:
            out.append((r, gia))
    return out


async def _khoi(
    conn: asyncpg.Connection,
    clinic_id: str,
    rows: Sequence[Mapping[str, Any]],
    ten_bang: str,
) -> dict[str, Any]:
    ds = await _them_gia(conn, clinic_id, rows)
    hien = ds[:TRAN_DONG]
    if len(ds) > TRAN_DONG:
        canh_bao_neu_day(ten_bang, len(ds), TRAN_DONG)
    ten = await ten_hien_hanh_theo_ma(
        conn, clinic_id, [r["service_code"] for r, _ in hien]
    )
    return {
        "tong": sum(g or 0 for _, g in ds),
        "so_dong": len(ds),
        "so_chua_gia": sum(1 for _, g in ds if g is None),
        "bi_cat": len(ds) > len(hien),
        "dong": [
            {
                "id": r["id"],
                "luc": r["luc"],
                "ten": ten.get(str(r["service_code"]), r["service_name"]),
                "visit_id": r["visit_id"],
                "khach_id": r["khach_id"],
                "ten_khach": r["ten_khach"],
                "ma_khach": r["ma_khach"],
                "so_tien": g,
                "tinh_trang": _tinh_trang(r),
            }
            for r, g in hien
        ],
    }


async def chot_moi(
    conn: asyncpg.Connection, clinic_id: str, *, tu: datetime, den: datetime
) -> dict[str, Any]:
    """Giá trị dịch vụ khách chốt trong ``[tu, den)`` + danh sách chỉ định."""
    rows = await conn.fetch(_CHOT_MOI_SQL, clinic_id, tu, den)
    return await _khoi(conn, clinic_id, rows, "tai_chinh.chot_moi")


async def chot_chua_lam(conn: asyncpg.Connection, clinic_id: str) -> dict[str, Any]:
    """Đã chốt, chưa làm xong, chưa huỷ — tính tới BÂY GIỜ."""
    rows = await conn.fetch(_CHUA_LAM_SQL, clinic_id)
    return await _khoi(conn, clinic_id, rows, "tai_chinh.chot_chua_lam")


__all__ = ["TRAN_DONG", "chot_chua_lam", "chot_moi", "gia_sau_giam"]
