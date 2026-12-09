"""Kho thuốc → nút "Báo cáo tổng hợp": ba bảng Kho / Quầy / Tổng theo lô (08/12/2026).
Router mỏng: luật ở `services/thuoc/bao_cao_tong_hop.py`. Gắn vào router `pharmacy`
(cùng tiền tố, cùng cửa đọc `_DOC` với các báo cáo kho khác)."""

from __future__ import annotations

from datetime import date
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from clinicai.api.identity import StaffIdentity
from clinicai.core.database import get_db_pool
from clinicai.permissions.cua_quyen import cua_quyen
from clinicai.services.thuoc.bao_cao_tong_hop import bao_cao_tong_hop

router = APIRouter()
_DOC = cua_quyen("pharmacy.view", "pharmacy.dispense")


class CotBang(BaseModel):
    ma: str
    nhan: str
    #: Chữ giải thích khi rê chuột vào tiêu đề cột (cột "Khác").
    goi_y: str | None = None


class DongLo(BaseModel):
    drug_catalog_id: str
    ten: str
    so_lo: str | None
    han_dung: date | None
    don_vi: str | None
    dau: float
    nhap: float
    xuat: float
    khac: float
    cuoi: float


class BangTongHop(BaseModel):
    ma: str
    ten: str
    cot: list[CotBang]
    co_khac: bool
    dong: list[DongLo]


class BaoCaoTongHop(BaseModel):
    tu: date
    den: date
    bang: list[BangTongHop]


@router.get("/pharmacy/bao-cao-tong-hop", response_model=BaoCaoTongHop)
async def doc_bao_cao_tong_hop(
    tu: str | None = None,
    den: str | None = None,
    identity: StaffIdentity = Depends(_DOC),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> dict[str, Any]:
    """Ba bảng theo lô trong khoảng ngày. Ngày rác → hôm nay (không 422/500)."""
    return await bao_cao_tong_hop(pool, identity=identity, tu=tu, den=den)
