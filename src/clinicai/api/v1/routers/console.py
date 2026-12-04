"""Bảng điều khiển của chủ sản phẩm — CHỈ chạy ngoài production.

Trang này cho xem toàn cảnh hệ thống (khung gửi phản hồi cũ đã gỡ — báo lỗi nay đi
nút nổi ở mọi màn, routers/bao_loi.py; phản hồi cũ vẫn đọc ở đây). Nó KHÔNG được
tồn tại ở production: nó liệt kê mọi tài khoản đăng nhập được, và một trang như
thế trên hệ đang phục vụ bệnh nhân là một bản đồ tấn công.

Chặn ở đây, không chỉ ở giao diện: một trang bị ẩn vẫn gọi được API nếu API
không tự từ chối.
"""

from __future__ import annotations

import os

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Response, status

from clinicai.api.identity import StaffIdentity
from clinicai.core.database import get_db_pool
from clinicai.permissions.cua_quyen import cua_quyen
from clinicai.services.console_service import ConsoleService

router = APIRouter()

# CHỈ LEGO (28/09/2026): cửa hỏi QUYỀN, không hỏi vai — xem permissions/cua_quyen.py.
_CONSOLE_GUARD = cua_quyen("ops.view")


def _refuse_in_production() -> None:
    # Đọc thẳng APP_ENV như phần còn lại của codebase (core/logging.py).
    # Mặc định coi là production khi không đặt: quên cấu hình
    # phải dẫn tới KHOÁ, không phải mở.
    if os.environ.get("APP_ENV", "production").lower() == "production":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không có trang này",
        )


@router.get("/console/overview")
async def console_overview(
    response: Response,
    identity: StaffIdentity = Depends(_CONSOLE_GUARD),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> dict[str, object]:
    """Toàn cảnh: khối lượng việc, tài khoản, số liệu ngày, phản hồi."""
    _refuse_in_production()
    response.headers["Cache-Control"] = "no-store"
    return await ConsoleService(pool).overview(clinic_id=identity.clinic_id)
