"""`payment.transfer_pending` — lần thu chuyển khoản đang chờ xác minh (chặng 4).

VÌ SAO CÓ. Lần thu CK chờ chỉ ghi dòng ``payment.pending_verification`` vào sổ cũ
``event_log`` (không lên bus), nên ba sổ (nợ, doanh thu, nghĩa vụ) không nghe thấy:
khách về rồi mới trả CK thì sổ nợ của lượt đứng yên tới khi xác minh, và thuốc thu
bằng CK chờ chưa vào doanh thu / nhận trước. Xác minh xong đã có
``payment.service_collected`` / ``medicine_collected`` — sự kiện này chỉ lấp
khoảng giữa.

Phát CÙNG giao dịch với dòng ``event_log`` ấy: ``_log_payment_event`` của
``payment_service`` gọi vào đây cho mọi sự kiện, hàm này chỉ phát khi đúng là CK
chờ (một chỗ gọi, hai nhánh thu — dịch vụ và thuốc/vật tư — cùng đi qua).
"""

from __future__ import annotations

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.events.catalogue_tai_chinh import ChuyenKhoanCho
from clinicai.events.emit import emit_event, nguoi

#: Tên dòng ``event_log`` cũ của lần thu CK chờ.
_CK_CHO_CU = "payment.pending_verification"


async def phat_neu_ck_cho(
    conn: asyncpg.Connection,
    ten_cu: str,
    cycle_id: str,
    visit_id: str,
    kind: str,
    so_tien: int | None,
    identity: StaffIdentity,
) -> None:
    if ten_cu != _CK_CHO_CU:
        return
    await emit_event(
        conn,
        ten="payment.transfer_pending",
        clinic_id=identity.clinic_id,
        aggregate_id=cycle_id,
        payload=ChuyenKhoanCho(
            visit_id=visit_id,
            payment_cycle_id=cycle_id,
            kind=kind,
            so_tien=int(so_tien or 0),
        ),
        boi=nguoi(identity),
        correlation_id=visit_id,
    )
