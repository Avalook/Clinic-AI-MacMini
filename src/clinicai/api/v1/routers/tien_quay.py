"""Tiền ở quầy: bảng theo thu ngân (tab Lịch sử), tiền lẻ đầu ca, truy ngược các con
số của Báo cáo cuối ngày. Mỏng — phạm vi được xem do hàm dịch vụ quyết."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

import asyncpg
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from clinicai.api.identity import StaffIdentity, get_current_identity
from clinicai.api.v1.routers.tai_chinh_bao_cao import BangThuNgan, DanhSachTien
from clinicai.core.database import get_db_pool
from clinicai.services.tai_chinh.doc import bang_thu_quay, dong_cuoi_ngay
from clinicai.services.tai_chinh.ghi.tien_le_dau_ca import ghi_tien_le

router = APIRouter()

NgayHoi = Annotated[str | None, Query(max_length=40)]
CaHoi = Annotated[str | None, Query(max_length=10)]
MaHoi = Annotated[str | None, Query(max_length=64)]
LoaiHoi = Annotated[str | None, Query(max_length=20)]
OHoi = Annotated[str, Query(max_length=40)]


class TienLe(BaseModel):
    """``phai_co`` = tiền lẻ + thực thu tiền mặt của người ấy trong ca ấy."""

    nguoi_id: str
    ten: str | None
    ngay: date
    ca: str
    so_tien: int
    ghi_chu: str | None
    luc: datetime
    thuc_thu_tien_mat: int
    phai_co: int


class BangThuQuay(BaseModel):
    bang: list[BangThuNgan]
    chi_cua_minh: bool
    tien_le: list[TienLe]
    ghi_tien_le_duoc: bool


class GhiTienLe(BaseModel):
    """``so_tien`` rỗng = bỏ khoản đã ghi của ca này."""

    kind: Literal["dich_vu", "thuoc"]
    so_tien: int | None = Field(None, ge=0)
    ghi_chu: str | None = Field(None, max_length=300)
    co_so: str | None = Field(None, max_length=64)


class DaGhiTienLe(BaseModel):
    ca: str
    so_tien: int | None


@router.get("/cashier/bang-thu", response_model=BangThuQuay)
async def xem_bang_thu(
    kind: str = Query("dich_vu", max_length=20),
    tu: NgayHoi = None,
    den: NgayHoi = None,
    ca: CaHoi = None,
    co_so: MaHoi = None,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> BangThuQuay:
    kq = await bang_thu_quay.bang_thu_quay(
        pool, identity, tu=tu, den=den, kind=kind, ca=ca, co_so=co_so
    )
    return BangThuQuay.model_validate(kq)


@router.get("/cashier/bang-thu/dong", response_model=DanhSachTien)
async def xem_dong_bang_thu(
    kind: str = Query("dich_vu", max_length=20),
    o: OHoi = "",
    hinh_thuc: LoaiHoi = None,
    tai_khoan: MaHoi = None,
    nguoi: MaHoi = None,
    tu: NgayHoi = None,
    den: NgayHoi = None,
    ca: CaHoi = None,
    co_so: MaHoi = None,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> DanhSachTien:
    kq = await bang_thu_quay.dong_cua_bang_thu_quay(
        pool,
        identity,
        tu=tu,
        den=den,
        kind=kind,
        ca=ca,
        co_so=co_so,
        o=o,
        hinh_thuc=hinh_thuc,
        tai_khoan=tai_khoan,
        nguoi=nguoi,
    )
    return DanhSachTien.model_validate(kq)


@router.post("/cashier/tien-le", response_model=DaGhiTienLe)
async def dat_tien_le(
    body: GhiTienLe,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> DaGhiTienLe:
    kq = await ghi_tien_le(
        pool,
        identity,
        quay=body.kind,
        so_tien=body.so_tien,
        ghi_chu=body.ghi_chu,
        co_so=body.co_so,
    )
    return DaGhiTienLe.model_validate(kq)


@router.get("/reports/cuoi-ngay/dong", response_model=DanhSachTien)
async def xem_dong_cuoi_ngay(
    o: OHoi = "",
    loai: LoaiHoi = None,
    hinh_thuc: LoaiHoi = None,
    tai_khoan: MaHoi = None,
    nguoi: MaHoi = None,
    tu: NgayHoi = None,
    den: NgayHoi = None,
    ca: CaHoi = None,
    co_so: MaHoi = None,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> DanhSachTien:
    kq = await dong_cuoi_ngay.dong_tien_cuoi_ngay(
        pool,
        identity,
        tu=tu,
        den=den,
        ca=ca,
        co_so=co_so,
        o=o,
        loai=loai,
        hinh_thuc=hinh_thuc,
        tai_khoan=tai_khoan,
        nguoi=nguoi,
    )
    return DanhSachTien.model_validate(kq)


@router.get("/reports/cuoi-ngay/no-thu-duoc", response_model=DanhSachTien)
async def xem_no_thu_duoc(
    tu: NgayHoi = None,
    den: NgayHoi = None,
    ca: CaHoi = None,
    co_so: MaHoi = None,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> DanhSachTien:
    kq = await dong_cuoi_ngay.no_thu_duoc_cuoi_ngay(
        pool, identity, tu=tu, den=den, ca=ca, co_so=co_so
    )
    return DanhSachTien.model_validate(kq)
