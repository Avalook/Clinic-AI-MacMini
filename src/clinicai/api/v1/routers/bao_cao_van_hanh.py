"""Báo cáo vận hành một ngày (tab Vận hành của /reports): trước ca, trong ca, từng bác
sĩ, trả kết quả hôm trước. Mỏng — cách đếm ở ``services/van_hanh``."""

from __future__ import annotations

from datetime import date, datetime

import asyncpg
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from clinicai.api.identity import StaffIdentity
from clinicai.core.database import get_db_pool
from clinicai.permissions.cua_quyen import cua_quyen
from clinicai.services.van_hanh import mot_ngay

router = APIRouter()
_XEM = cua_quyen("report.view")


class Cot(BaseModel):
    ma: str
    ten: str


class HangDem(BaseModel):
    """``so``: "tong" và từng mã cột."""

    ma: str
    nhan: str
    cap: int
    giai_thich: str | None
    so: dict[str, int]


class BacSiCa(BaseModel):
    ten: str
    tong: int
    ca: dict[str, int]


class BacSiDichVu(BaseModel):
    bac_si: str
    dich_vu: str
    chi_dinh: int
    thuc_hien: int


class BaoCaoVanHanh(BaseModel):
    ngay: date
    cot: list[Cot]
    truoc_ca: list[HangDem]
    trong_ca: list[HangDem]
    theo_ca: list[HangDem]
    bac_si_ca: list[BacSiCa]
    bac_si_dich_vu: list[BacSiDichVu]
    ngay_kham_truoc: date | None
    tra_ket_qua: list[HangDem]


class KhachVanHanh(BaseModel):
    id: str
    luc: datetime
    loai: str | None
    ten_khach: str | None
    ma_bn: str | None
    bac_si: str | None
    ghi_chu: str | None


@router.get("/reports/van-hanh", response_model=BaoCaoVanHanh)
async def xem_bao_cao_van_hanh(
    ngay: str | None = Query(None, max_length=40),
    co_so: str | None = Query(None, max_length=64),
    identity: StaffIdentity = Depends(_XEM),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> object:
    return await mot_ngay.bao_cao_van_hanh(pool, identity, ngay=ngay, co_so=co_so)


@router.get("/reports/van-hanh/khach", response_model=list[KhachVanHanh])
async def khach_van_hanh(
    hang: str = Query(max_length=40),
    cot: str | None = Query(None, max_length=40),
    ngay: str | None = Query(None, max_length=40),
    co_so: str | None = Query(None, max_length=64),
    identity: StaffIdentity = Depends(_XEM),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> object:
    """Khách đứng sau một con số của báo cáo vận hành."""
    return await mot_ngay.khach_cua_o(
        pool, identity, ngay=ngay, co_so=co_so, hang=hang, cot=cot
    )
