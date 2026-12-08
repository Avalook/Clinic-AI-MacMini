"""Màn Kho thuốc hỏi: người này sửa được KHO, QUẦY không, đang trực ca nào (08/12/2026).

Router mỏng: luật ở `permissions/kho_quay.py`. Cờ chỉ để ẩn / hiện nút — mọi lệnh ghi
vẫn tự kiểm ở cửa của nó (`permissions/cua_kho_quay.py`)."""

from __future__ import annotations

from datetime import date

import asyncpg
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from clinicai.api.identity import StaffIdentity
from clinicai.core.database import get_db_pool
from clinicai.permissions.cua_quyen import cua_quyen
from clinicai.permissions.kho_quay import quyen_kho_quay

router = APIRouter()
_DOC = cua_quyen("pharmacy.view", "pharmacy.dispense")


class CaTruc(BaseModel):
    ngay: date
    ca: str


class QuyenKhoQuayKq(BaseModel):
    #: Thủ kho (hoặc Quản lý): mọi nút ghi ở KHO.
    sua_kho: bool
    #: Thủ kho, hoặc đang trực quầy thuốc trong giờ ca: nút ghi ở QUẦY.
    sua_quay: bool
    #: (ngày, ca) đang trực — lần kiểm kê đã chốt chỉ sửa được khi trùng một dòng ở đây
    #: (Thủ kho thì sửa mọi lần, xem `sua_kho`).
    ca_truc: list[CaTruc]


@router.get("/pharmacy/quyen-kho-quay", response_model=QuyenKhoQuayKq)
async def doc_quyen_kho_quay(
    identity: StaffIdentity = Depends(_DOC),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> QuyenKhoQuayKq:
    async with pool.acquire() as conn:
        q = await quyen_kho_quay(conn, identity)
    return QuyenKhoQuayKq(
        sua_kho=q.sua_kho,
        sua_quay=q.sua_quay,
        ca_truc=[CaTruc(ngay=n, ca=c) for n, c in q.ca_truc],
    )
