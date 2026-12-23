"""Sự kiện của phiếu hoàn tiền — lập (chờ chi), đã chi, đóng không chi.

Tách khỏi `hoan_tien_service.py` (đã quá trần kích thước). Ba bước là ba sự việc
khác nhau cho sổ nghĩa vụ: lập phiếu chờ → chờ hoàn tăng; chi xong → chờ hoàn về 0
và tiền ra; đóng (thất bại / huỷ) → chờ hoàn về 0, tiền quay lại ví / nhận trước.
Tên sự kiện viết chữ ngay ở ``ten=`` để test dây chết đọc được.

Lập phiếu (``cho``, hoặc ``chi_ngay`` = tiền mặt chi luôn) là lệnh tiêu tiền khách
đang giữ ở phòng khám: kiểm ví không âm (3c) — tiền thừa của một lượt có thể đã
được trả bằng ví cho lượt khác. Xác nhận phiếu đang chờ (``chi``) không kiểm: ví đã
trừ lúc lập, tiền có thể đã chuyển đi.
"""

from __future__ import annotations

from typing import Literal

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.events.catalogue import DaHoanTien
from clinicai.events.emit import emit_event, nguoi
from clinicai.services.tai_chinh.vi import chan_vi_am


async def phat_hoan(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    *,
    buoc: Literal["chi", "chi_ngay", "cho", "dong"],
    visit_id: str,
    refund_id: str,
    so_tien: int,
) -> None:
    p = DaHoanTien(visit_id=visit_id, refund_id=refund_id, so_tien=so_tien)
    cid, boi = identity.clinic_id, nguoi(identity)
    if buoc in ("cho", "chi_ngay"):
        khach = await conn.fetchval(
            "SELECT clinic_patient_id::text FROM public.visit"
            " WHERE clinic_id = $1::uuid AND visit_id = $2::uuid",
            cid,
            visit_id,
        )
        await chan_vi_am(conn, cid, khach)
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
