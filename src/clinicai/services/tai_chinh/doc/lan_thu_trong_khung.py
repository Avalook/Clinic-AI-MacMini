"""Lần thu nào thuộc khung đang xem — một điều kiện cho cả danh sách lẫn số trên tab.

Trước đây sổ "Đã thu" và con số trên tab chép điều kiện riêng: thêm phiếu trả trộn
(tiền mặt vào két từ lúc lập phiếu) vào danh sách thì số trên tab lệch.
"""

from __future__ import annotations

from datetime import date, datetime

import asyncpg

from clinicai.services.tai_chinh.doc.dong_tien import CO_TIEN_MAT

# Tham số: $1 phòng khám · $2, $3 từ–đến ngày · $4 loại tiền · $6, $7 các khung giờ
# được xem (NULL = không giới hạn) · $8 người chỉ xem sổ của mình (NULL = mọi người).
#: Phiếu có một việc tiền rơi vào khung: trả trộn thì tiền mặt vào két lúc lập phiếu,
#: ra két lúc huỷ khi còn chờ; phiếu nào cũng tính ở lúc tiền về. Phiếu chưa có tiền
#: (tab Giao dịch có hiện) và phiếu của chính người xem hiện thêm ở lúc lập.
PHIEU_TRONG_KHUNG = f"""
                   ($8::uuid IS NULL OR pc.created_by=$8::uuid
                        OR pc.confirmed_by=$8::uuid)
                   AND EXISTS(SELECT 1 FROM (VALUES
                       (pc.created_by=$8::uuid OR pc.paid_at IS NULL
                        OR {CO_TIEN_MAT}, pc.created_at),
                       (pc.status = 'CANCELLED' AND {CO_TIEN_MAT}, pc.closed_at),
                       (pc.paid_at IS NOT NULL, pc.paid_at)) m(co,luc)
                     WHERE m.co AND ($6::timestamptz[] IS NULL OR EXISTS(
                         SELECT 1 FROM unnest($6::timestamptz[],$7::timestamptz[])
                         AS k(tu,den) WHERE m.luc>=k.tu AND m.luc<k.den))
                       AND (m.luc AT TIME ZONE 'Asia/Ho_Chi_Minh')::date
                           BETWEEN $2::date AND $3::date)"""

#: Sổ "Đã thu": chỉ phiếu đã có tiền thật.
LAN_THU_TRONG_KHUNG = f"""
                 pc.clinic_id = $1::uuid AND pc.kind = $4
                   AND (pc.paid_at IS NOT NULL OR {CO_TIEN_MAT})
                   AND {PHIEU_TRONG_KHUNG}"""

_DEM_SQL = f"""
SELECT count(DISTINCT x.visit_id) FROM (
    SELECT pc.visit_id FROM payment_cycle pc WHERE {LAN_THU_TRONG_KHUNG}
    UNION ALL
    SELECT r.visit_id FROM payment_refund r
     WHERE r.clinic_id = $1::uuid AND r.kind = $4
       AND ($8::uuid IS NULL OR r.created_by=$8::uuid
         OR r.completed_by=$8::uuid OR EXISTS(
             SELECT 1 FROM payment_cycle pc
              WHERE pc.clinic_id=r.clinic_id
                AND pc.payment_cycle_id=r.payment_cycle_id
                AND (pc.created_by=$8::uuid OR pc.confirmed_by=$8::uuid)))
       AND r.status IN ('PENDING', 'COMPLETED')
       AND (r.created_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date
           BETWEEN $2::date AND $3::date
       AND ($6::timestamptz[] IS NULL OR EXISTS(
            SELECT 1 FROM unnest($6::timestamptz[],$7::timestamptz[]) AS k(tu,den)
             WHERE r.created_at>=k.tu AND r.created_at<k.den))) x
 WHERE coalesce(public.co_so_cua_luot($1::uuid, x.visit_id), $5::uuid)
       IS NOT DISTINCT FROM
       coalesce($5::uuid, public.co_so_cua_luot($1::uuid, x.visit_id))
"""


async def dem_khach_da_thu(
    pool: asyncpg.Pool,
    clinic_id: str,
    ngay: date,
    location_id: str | None,
    scope_starts: list[datetime] | None = None,
    scope_ends: list[datetime] | None = None,
    scope_actor: str | None = None,
) -> int:
    """Số khách ở tab "Đã thu ngày …" của quầy dịch vụ — cùng tập với
    ``QuayThuService.lich_su`` đúng ngày ấy: lần thu đã nhận tiền hoặc khoản hoàn.
    ``location_id`` None = không lọc cơ sở."""
    return int(
        await pool.fetchval(
            _DEM_SQL,
            clinic_id,
            ngay,
            ngay,
            "dich_vu",
            location_id,
            scope_starts,
            scope_ends,
            scope_actor,
        )
        or 0
    )


__all__ = ["LAN_THU_TRONG_KHUNG", "PHIEU_TRONG_KHUNG", "dem_khach_da_thu"]
