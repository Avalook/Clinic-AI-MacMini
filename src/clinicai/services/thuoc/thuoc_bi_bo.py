"""``medicine.declined``: khách BỎ / LẤY BỚT thuốc ở bản thanh toán cuối (Tuyền
24/09/2026). Tách khỏi `payment_service` (quá trần) ngày 30/11/2026.

Dòng bị KHOÁ vì hết hàng (`thuoc.hoa_don_thuoc`) không nằm trong ảnh chụp lần thu
nhưng KHÔNG phải khách bỏ — quầy không có hàng để bán. Người gọi truyền id các dòng
khoá của hoá đơn vừa dựng; không phát sự kiện cho chúng (dòng thời gian khách không
được ghi "khách không lấy" sai).
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.events.catalogue import ThuocBiBo
from clinicai.events.emit import emit_event, nguoi

_SQL = """
-- C19: quầy đặt số khác thì mốc so là SỐ BÁC SĨ KÊ GỐC (so_luong_ke_goc),
-- không phải số quầy vừa đặt — giảm dưới số kê vẫn là "lấy bớt".
SELECT r.id::text AS id, r.nguon,
       coalesce(public.so_luong_tu_van_ban(r.so_luong_ke_goc),
                r.quantity_num) AS quantity_num,
       coalesce(sum(bl.quantity), 0) AS da_thu
  FROM public.prescription r
  LEFT JOIN public.payment_bill_line bl
    ON bl.clinic_id = r.clinic_id AND bl.payment_cycle_id = $3::uuid
   AND bl.source_type = 'prescription' AND bl.source_id = r.id::text
 WHERE r.clinic_id = $1::uuid AND r.visit_id = $2::uuid
   AND r.removed_at IS NULL
 GROUP BY r.id, r.nguon, r.quantity_num, r.so_luong_ke_goc
"""


async def phat_thuoc_bi_bo(
    conn: asyncpg.Connection,
    *,
    identity: StaffIdentity,
    visit_id: str,
    cycle_id: str,
    dong_khoa: Iterable[str] = (),
) -> None:
    """So đơn hiện hành với ảnh chụp hoá đơn của CHÍNH lần thu này — không suy từ
    trạng thái nào khác. Cùng giao dịch với lần thu: tiền nhận ⇔ sự kiện có."""
    khoa = {str(x) for x in dong_khoa}
    for r in await conn.fetch(_SQL, identity.clinic_id, visit_id, cycle_id):
        ke = r["quantity_num"]
        da_thu = Decimal(str(r["da_thu"]))
        # Bỏ hẳn (0) hoặc lấy bớt so với số kê. Số kê không rõ mà vẫn thu thì
        # không có gì để so — bỏ qua. Dòng khoá vì hết hàng: không phải khách bỏ.
        if (
            r["id"] in khoa
            or (ke is None and da_thu > 0)
            or (ke is not None and da_thu >= Decimal(str(ke)))
        ):
            continue
        await emit_event(
            conn,
            ten="medicine.declined",
            clinic_id=identity.clinic_id,
            aggregate_id=visit_id,
            payload=ThuocBiBo(
                visit_id=visit_id,
                prescription_id=r["id"],
                payment_cycle_id=cycle_id,
                nguon=r["nguon"],
                so_ke=format(Decimal(str(ke)).normalize(), "f")
                if ke is not None
                else None,
                so_mua=format(da_thu.normalize(), "f"),
            ),
            boi=nguoi(identity),
            correlation_id=visit_id,
        )


__all__ = ["phat_thuoc_bi_bo"]
