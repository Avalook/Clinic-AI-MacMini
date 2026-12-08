"""Cửa FastAPI cho luật kho / quầy thuốc (`permissions/kho_quay.py`).

Router chỉ đổi ``Depends(_GHI)`` sang một trong bốn cửa dưới — không thêm dòng kiểm
quyền vào thân lệnh (router nhà thuốc đã ở trần kích thước). Cửa cần biết LÔ hay LẦN
KIỂM KÊ thì đọc từ đường dẫn / thân yêu cầu; lệnh bên trong vẫn tự báo nếu không thấy.
"""

from __future__ import annotations

import asyncpg
from fastapi import Depends, Request

from clinicai.api.identity import StaffIdentity, get_current_identity
from clinicai.api.than_json import than_json
from clinicai.core.database import get_db_pool
from clinicai.permissions.cua_quyen import cua_quyen
from clinicai.permissions.kho_quay import (
    CAU_KHO,
    QUYEN_THU_KHO,
    doi_sua_lan_kiem_ke,
    doi_sua_lo,
    doi_sua_quay,
)

#: KHO: chỉ Thủ kho (và Quản lý — có mọi khối).
cua_thu_kho = cua_quyen(QUYEN_THU_KHO, cau=CAU_KHO)


async def cua_quay(
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> StaffIdentity:
    """QUẦY: Thủ kho, hoặc người đang trực quầy thuốc trong giờ ca."""
    async with pool.acquire() as conn:
        await doi_sua_quay(conn, identity)
    return identity


async def cua_lo(
    request: Request,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> StaffIdentity:
    """Sửa / điều chỉnh / huỷ / hoàn huỷ một LÔ: lô ở kho theo luật kho, ở quầy theo
    luật quầy. FastAPI đã đọc thân yêu cầu trước khi giải cửa — đọc lại lấy từ bộ
    nhớ."""
    than = await than_json(request)
    async with pool.acquire() as conn:
        await doi_sua_lo(
            conn,
            identity,
            lo_id=than.get("drug_batch_id"),
            txn_id=than.get("inventory_txn_id"),
        )
    return identity


async def cua_lan_kiem_ke(
    phieu_id: str,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> StaffIdentity:
    """Ghi vào một lần kiểm kê (`/kiem-ke-ca/{phieu_id}/…`)."""
    async with pool.acquire() as conn:
        await doi_sua_lan_kiem_ke(conn, identity, phieu_id)
    return identity


__all__ = ["cua_lan_kiem_ke", "cua_lo", "cua_quay", "cua_thu_kho"]
