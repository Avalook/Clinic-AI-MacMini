"""Cấp quyền Thủ kho cho người thử (luật kho / quầy thuốc, Tuyền 08/12/2026).

Từ 08/12 mọi lệnh ghi KHO cần `pharmacy.kho.manage` (khối `thu_kho`), lệnh ghi QUẦY cần
Thủ kho hoặc đang trực quầy trong giờ ca. Bài đo việc khác (khoá gửi lại, tồn, sổ…) mà
gửi lệnh qua HTTP thì cấp Thủ kho cho người gửi — luật quyền đo ở
`tests/services/test_quyen_kho_quay_db.py`.
"""

from __future__ import annotations

from typing import Any

from clinicai.api.identity import StaffIdentity


async def cap_thu_kho(pool: Any, ai: StaffIdentity) -> None:
    await pool.execute(
        "INSERT INTO capability_grant (clinic_id, staff_id, capability, scope_type,"
        " tu_khoi, ly_do) VALUES ($1::uuid, $2::uuid, 'pharmacy.kho.manage',"
        " 'CLINIC', 'thu_kho', 'test')",
        ai.clinic_id,
        ai.staff_id,
    )
