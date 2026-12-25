"""Tài chính chặng 5 — quầy sửa được việc đi cùng tiền. Router mỏng.

Q1: dòng dịch vụ ĐÃ THU của một lượt cho nút "Khách không làm dịch vụ này" (bấm nút
đi cửa bỏ chỉ định có sẵn ``/luot-kham/orders/{id}/huy-chi-dinh``). Q4: "Dịch vụ đã
về còn chờ" ở Việc tồn + [Làm đợt sau] / [Bỏ hẹn]."""

from __future__ import annotations

import asyncpg
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from clinicai.api.identity import StaffIdentity, get_current_identity
from clinicai.core.database import get_db_pool
from clinicai.services.tai_chinh.doc.da_ve_con_cho import da_ve_con_cho
from clinicai.services.tai_chinh.ghi.hen_lam_dot_sau import (
    bo_hen_lam_dot_sau,
    hen_lam_dot_sau,
)
from clinicai.services.tai_chinh.ghi.khach_khong_lam import dong_da_thu_cua_luot

router = APIRouter()


class DongDaThu(BaseModel):
    order_id: str
    ten: str | None
    so_tien: int
    #: Buổi lẻ của liệu trình: bỏ thì tiền GIỮ trong gói, không vào ví.
    giu_trong_goi: bool
    duoc: bool
    ly_do_khong: str | None


class DongDaThuCuaLuot(BaseModel):
    visit_id: str | None
    co_quyen: bool
    dong: list[DongDaThu]


@router.get("/tai-chinh/luot/{visit_id}/dong-da-thu", response_model=DongDaThuCuaLuot)
async def xem_dong_da_thu(
    visit_id: str,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> DongDaThuCuaLuot:
    return DongDaThuCuaLuot.model_validate(
        await dong_da_thu_cua_luot(pool, identity, visit_id)
    )


class DongDaVeConCho(BaseModel):
    order_id: str
    visit_id: str
    patient_id: str | None
    ten: str | None
    ma_bn: str | None
    ten_dv: str | None
    so_tien: int
    luc: str | None
    phong: str | None
    dang_lam: bool
    luot_da_dong: bool
    #: None: mở phòng ra không có thẻ của khách → màn hiện ``ly_do_khong_bam``.
    phong_href: str | None
    ly_do_khong_bam: str | None
    #: "đã có kết quả" / "đối tác đã nhận mẫu" / None.
    dau_ket_qua: str | None
    hen_id: str | None
    hen_luc: str | None
    hen_ghi_chu: str | None
    co_the_hen: bool
    co_the_bo_hen: bool
    co_the_bo: bool


class DaVeConCho(BaseModel):
    #: False: danh sách rỗng vì không được xem, KHÔNG phải vì hết khách chờ.
    duoc_xem: bool
    co_quyen: bool
    tong: int
    dong: list[DongDaVeConCho]
    da_hen: list[DongDaVeConCho]


class HenVao(BaseModel):
    order_id: str = Field(max_length=64)
    ghi_chu: str | None = Field(default=None, max_length=500)


class BoHenVao(BaseModel):
    ly_do: str | None = Field(default=None, max_length=500)


class HenRa(BaseModel):
    hen_id: str
    order_id: str


@router.get("/tai-chinh/da-ve-con-cho", response_model=DaVeConCho)
async def xem_da_ve_con_cho(
    co_so: str | None = Query(default=None, max_length=64),
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> DaVeConCho:
    return DaVeConCho.model_validate(await da_ve_con_cho(pool, identity, co_so=co_so))


@router.post("/tai-chinh/hen-lam-dot-sau", response_model=HenRa)
async def ghi_hen_lam_dot_sau(
    body: HenVao,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> HenRa:
    r = await hen_lam_dot_sau(
        pool, identity, order_id=body.order_id, ghi_chu=body.ghi_chu
    )
    return HenRa.model_validate(r)


@router.post("/tai-chinh/hen-lam-dot-sau/{hen_id}/bo", response_model=HenRa)
async def bo_hen(
    hen_id: str,
    body: BoHenVao,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> HenRa:
    r = await bo_hen_lam_dot_sau(pool, identity, hen_id=hen_id, ly_do=body.ly_do)
    return HenRa.model_validate(r)
