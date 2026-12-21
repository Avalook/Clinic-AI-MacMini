"""Sự kiện của phiếu hoàn tiền — lập (chờ chi), đã chi, đóng không chi.

Tách khỏi `hoan_tien_service.py` (đã quá trần kích thước). Ba bước là ba sự việc
khác nhau cho sổ nghĩa vụ: lập phiếu chờ → chờ hoàn tăng; chi xong → chờ hoàn về 0
và tiền ra; đóng (thất bại / huỷ) → chờ hoàn về 0, tiền quay lại ví / nhận trước.
Tên sự kiện viết chữ ngay ở ``ten=`` để test dây chết đọc được.
"""

from __future__ import annotations

from typing import Literal

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.events.catalogue import DaHoanTien
from clinicai.events.emit import emit_event, nguoi


async def phat_hoan(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    *,
    buoc: Literal["chi", "cho", "dong"],
    visit_id: str,
    refund_id: str,
    so_tien: int,
) -> None:
    p = DaHoanTien(visit_id=visit_id, refund_id=refund_id, so_tien=so_tien)
    cid, boi = identity.clinic_id, nguoi(identity)
    if buoc == "cho":
        await emit_event(
            conn,
            ten="payment.refund_requested",
            clinic_id=cid,
            aggregate_id=refund_id,
            payload=p,
            boi=boi,
            correlation_id=visit_id,
        )
    elif buoc == "dong":
        await emit_event(
            conn,
            ten="payment.refund_closed",
            clinic_id=cid,
            aggregate_id=refund_id,
            payload=p,
            boi=boi,
            correlation_id=visit_id,
        )
    else:
        await emit_event(
            conn,
            ten="payment.refunded",
            clinic_id=cid,
            aggregate_id=refund_id,
            payload=p,
            boi=boi,
            correlation_id=visit_id,
        )


__all__ = ["phat_hoan"]
