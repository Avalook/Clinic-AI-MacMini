"""Huỷ phiếu thu / huỷ lần chờ: kiểm ví rồi phát ``payment.collection_undone``.

Huỷ phiếu GỐC là rút tiền khỏi lượt. Nếu phần tiền thừa của nó đã được trả bằng ví
cho lượt khác thì ví âm → 409, cả lệnh huỷ.
"""

from __future__ import annotations

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.events.catalogue import LanThuDaHoanTac
from clinicai.events.emit import emit_event, nguoi
from clinicai.services.tai_chinh.ghi.khach_khong_lam import chan_vi_am_cua_luot


async def phat_hoan_tac(
    conn: asyncpg.Connection,
    *,
    identity: StaffIdentity,
    visit_id: str,
    cycle_id: str,
    kind: str,
    so_tien: int,
    truoc: str,
    ly_do: str | None,
) -> None:
    """Gọi SAU khi đã đổi trạng thái lần thu, CÙNG giao dịch: dòng thời gian của
    lượt ghi "Hoàn tác lần thu" (ai, lúc nào, bao nhiêu)."""
    await chan_vi_am_cua_luot(conn, identity.clinic_id, visit_id)
    await emit_event(
        conn,
        ten="payment.collection_undone",
        clinic_id=identity.clinic_id,
        aggregate_id=cycle_id,
        payload=LanThuDaHoanTac(
            visit_id=visit_id,
            payment_cycle_id=cycle_id,
            kind=kind,
            so_tien=int(so_tien),
            truoc=truoc,
            ly_do=ly_do,
        ),
        boi=nguoi(identity),
        correlation_id=visit_id,
    )


__all__ = ["phat_hoan_tac"]
