"""Màn "Nợ và ví khách" của quản lý (kế hoạch tài chính 4.6, M14). Router mỏng."""

from __future__ import annotations

from typing import Literal

import asyncpg
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from clinicai.api.identity import StaffIdentity, get_current_identity
from clinicai.core.database import get_db_pool
from clinicai.services.tai_chinh.doc.no_va_vi import no_va_vi
from clinicai.services.tai_chinh.ghi.xu_ly_no import (
    dat_so_ngay_nhac,
    hoan_vi,
    khoi_phuc_no,
    xoa_no,
)

router = APIRouter()


class DongNo(BaseModel):
    khach_id: str
    ten_khach: str | None
    ma_khach: str | None
    so_dien_thoai: str | None
    visit_id: str | None
    ngay_kham: str | None
    nguon: str
    so_tien: int
    tuoi_ngay: int
    nhom_tuoi: str
    can_nhac: bool
    co_the_xoa: bool


class DongXoaNo(BaseModel):
    id: str
    visit_id: str
    ten_khach: str | None
    ma_khach: str | None
    so_tien: int
    ly_do: str
    luc: str
    boi: str | None
    con_hieu_luc: bool
    khoi_phuc_luc: str | None
    khoi_phuc_boi: str | None
    ly_do_khoi_phuc: str | None
    co_the_khoi_phuc: bool


class DongVi(BaseModel):
    khach_id: str
    ten_khach: str | None
    ma_khach: str | None
    so_dien_thoai: str | None
    visit_id: str | None
    ngay_kham: str | None
    nguon: str
    so_tien: int
    vi_khach: int
    con_lai: int
    co_the_hoan: bool
    hoan_toi_da: int
    dang_thua: int | None
    ly_do_khong: str | None


class NoVaVi(BaseModel):
    so_ngay_nhac: int
    co_the_xu_ly: bool
    nhom_tuoi: list[str]
    no: list[DongNo]
    da_xoa: list[DongXoaNo]
    vi: list[DongVi]


class HoanViVao(BaseModel):
    visit_id: str = Field(max_length=64)
    ly_do: str = Field(max_length=500)
    #: Bỏ trống = theo hình thức lần thu gốc.
    method: Literal["CASH", "TRANSFER"] | None = None
    #: Bỏ trống = hoàn hết phần của lượt.
    so_tien: int | None = None
    #: ``dang_thua`` của dòng màn đang hiện; khác số lúc hoàn → 409.
    da_thay: int | None = None


class HoanViRa(BaseModel):
    so_tien: int
    refund_ids: list[str]


class XoaNoVao(BaseModel):
    visit_id: str = Field(max_length=64)
    ly_do: str = Field(max_length=500)


class KhoiPhucVao(BaseModel):
    ly_do: str = Field(max_length=500)


class SoNgayVao(BaseModel):
    so_ngay: int


class XoaNoRa(BaseModel):
    xoa_no_id: str
    so_tien: int


class SoNgayRa(BaseModel):
    so_ngay: int
    so_ngay_cu: int


@router.get("/tai-chinh/no-va-vi", response_model=NoVaVi)
async def xem_no_va_vi(
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> NoVaVi:
    return NoVaVi.model_validate(await no_va_vi(pool, identity))


@router.post("/tai-chinh/xoa-no", response_model=XoaNoRa)
async def xoa_no_cua_luot(
    body: XoaNoVao,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> XoaNoRa:
    r = await xoa_no(pool, identity, visit_id=body.visit_id, ly_do=body.ly_do)
    return XoaNoRa.model_validate(r)


@router.post("/tai-chinh/xoa-no/{xoa_no_id}/khoi-phuc", response_model=XoaNoRa)
async def khoi_phuc_no_da_xoa(
    xoa_no_id: str,
    body: KhoiPhucVao,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> XoaNoRa:
    r = await khoi_phuc_no(pool, identity, xoa_no_id=xoa_no_id, ly_do=body.ly_do)
    return XoaNoRa.model_validate(r)


@router.post("/tai-chinh/hoan-vi", response_model=HoanViRa)
async def hoan_vi_cua_luot(
    body: HoanViVao,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> HoanViRa:
    r = await hoan_vi(
        pool,
        identity,
        visit_id=body.visit_id,
        ly_do=body.ly_do,
        method=body.method,
        so_tien=body.so_tien,
        da_thay=body.da_thay,
    )
    return HoanViRa.model_validate(r)


@router.put("/tai-chinh/so-ngay-nhac-no", response_model=SoNgayRa)
async def dat_so_ngay_nhac_no(
    body: SoNgayVao,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> SoNgayRa:
    return SoNgayRa.model_validate(
        await dat_so_ngay_nhac(pool, identity, so_ngay=body.so_ngay)
    )
