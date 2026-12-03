"""Tiền của phần thuốc khách trả — theo dòng hoá đơn ĐÃ THU của dòng đơn.

Một luật với hoàn tiền ở thu ngân (`thuoc.tien_hoan.tien_hoan_theo_so_luong`): đơn
giá ảnh chụp, dòng có giảm giá thì chia theo tỉ lệ, lấy nốt phần cuối thì lấy hết tiền
còn lại. "Còn" trừ cả khoản đã hoàn ở thu ngân lẫn tiền đã ghi ở sổ `tien_hoan_thuoc`.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import asyncpg

from clinicai.api.exceptions import ConflictError
from clinicai.api.identity import StaffIdentity
from clinicai.services.pharmacy_service import _phan_tra_theo_don_vi_ban
from clinicai.services.thuoc.tien_hoan import tien_hoan_theo_so_luong


@dataclass(frozen=True)
class TienTra:
    so_luong_ban: Decimal
    tien: int
    bill_line_id: str | None
    # Vì sao 0đ (dòng chưa thu, chờ xác minh, đã hoàn hết…) — để màn nói rõ.
    ghi_chu: str | None = None


_SQL_DONG = """
SELECT bl.id::text AS line_id, bl.quantity AS so_luong, bl.unit_price AS don_gia,
       bl.line_total, coalesce(bl.discount_allocated, 0) AS giam, c.paid_at,
       coalesce((SELECT sum(l.quantity) FROM public.payment_refund_line l
                   JOIN public.payment_refund r
                     ON r.refund_id = l.refund_id AND r.clinic_id = l.clinic_id
                  WHERE l.clinic_id = bl.clinic_id AND l.payment_bill_line_id = bl.id
                    AND r.status IN ('PENDING', 'COMPLETED')), 0) AS da_hoan,
       coalesce((SELECT sum(l.amount) FROM public.payment_refund_line l
                   JOIN public.payment_refund r
                     ON r.refund_id = l.refund_id AND r.clinic_id = l.clinic_id
                  WHERE l.clinic_id = bl.clinic_id AND l.payment_bill_line_id = bl.id
                    AND r.status IN ('PENDING', 'COMPLETED')), 0) AS da_hoan_tien,
       coalesce((SELECT sum(t.so_luong_ban) FROM public.tien_hoan_thuoc t
                  WHERE t.clinic_id = bl.clinic_id
                    AND t.payment_bill_line_id = bl.id), 0) AS da_tra,
       coalesce((SELECT sum(t.so_tien) FROM public.tien_hoan_thuoc t
                  WHERE t.clinic_id = bl.clinic_id
                    AND t.payment_bill_line_id = bl.id), 0) AS da_tra_tien
  FROM public.payment_bill_line bl
  JOIN public.payment_cycle c
    ON c.clinic_id = bl.clinic_id AND c.payment_cycle_id = bl.payment_cycle_id
 WHERE bl.clinic_id = $1::uuid AND bl.source_type = 'prescription'
   AND bl.source_id = $2 AND bl.billing_owner = 'CLINIC'
   AND c.status IN ('PAID', 'PENDING_VERIFICATION')
 ORDER BY (c.paid_at IS NULL), c.paid_at DESC
 LIMIT 1
"""


async def so_ban_cua(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    don: Any,
    prescription_id: str,
    luong: Decimal,
    don_vi_lo: str | None,
) -> Decimal:
    """`luong` theo đơn vị LÔ → đơn vị ĐÃ BÁN của dòng (cùng hàm hoàn tác giao dùng)."""
    doi = await _phan_tra_theo_don_vi_ban(
        conn, identity, don, prescription_id, luong, don_vi_lo
    )
    return luong if doi is None else doi


async def tien_tra(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    *,
    prescription_id: str,
    so_luong_ban: Decimal,
    ca_dong: bool = False,
) -> TienTra:
    """Tiền trả lại cho `so_luong_ban` của dòng đơn. `ca_dong=True`: tiền của phần đã
    giao theo giá gốc, không trừ phần đã hoàn / đã trả (cột "Tiền" của đơn cũ)."""
    d = await conn.fetchrow(_SQL_DONG, identity.clinic_id, prescription_id)
    if d is None:
        return TienTra(so_luong_ban, 0, None, "Dòng thuốc này chưa thu tiền")
    if d["paid_at"] is None and not ca_dong:
        return TienTra(so_luong_ban, 0, d["line_id"], "Tiền đang chờ xác minh CK")
    tong = Decimal(str(d["so_luong"]))
    line_total = int(d["line_total"])
    if ca_dong:
        con_sl, con_tien = tong, line_total
    else:
        con_sl = tong - Decimal(str(d["da_hoan"])) - Decimal(str(d["da_tra"]))
        con_tien = line_total - int(d["da_hoan_tien"]) - int(d["da_tra_tien"])
    if con_sl <= 0 or con_tien <= 0:
        return TienTra(so_luong_ban, 0, d["line_id"], "Dòng này đã hoàn hết tiền")
    tien = tien_hoan_theo_so_luong(
        so_luong_ban,
        so_luong_tong=tong,
        con_sl=con_sl,
        con_tien=con_tien,
        don_gia=Decimal(str(d["don_gia"] or 0)),
        line_total=line_total,
        giam=int(d["giam"]),
    )
    return TienTra(so_luong_ban, max(tien, 0), d["line_id"])


async def tien_an_toan(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    *,
    don: Any,
    prescription_id: str,
    luong: Decimal,
    don_vi_lo: str | None,
    ca_dong: bool = False,
) -> TienTra | None:
    """Như `tien_tra` nhưng thiếu hệ số đổi đơn vị thì trả None (màn hiện "—")."""
    try:
        ban = await so_ban_cua(conn, identity, don, prescription_id, luong, don_vi_lo)
    except ConflictError:
        return None
    return await tien_tra(
        conn,
        identity,
        prescription_id=prescription_id,
        so_luong_ban=ban,
        ca_dong=ca_dong,
    )
