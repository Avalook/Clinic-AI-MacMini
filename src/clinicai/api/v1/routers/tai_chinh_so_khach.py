"""Khung "Sổ tiền của khách" ở màn Nợ và ví khách (kế hoạch tài chính 4.6). Router
mỏng: quyền và mọi con số ở ``services/tai_chinh/doc/so_khach.py``."""

from __future__ import annotations

import asyncpg
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from clinicai.api.identity import StaffIdentity, get_current_identity
from clinicai.core.database import get_db_pool
from clinicai.services.tai_chinh.doc.so_khach import so_tien_cua_khach

router = APIRouter()


class BonSo(BaseModel):
    vi: int
    nhan_truoc: int
    cho_hoan: int
    khach_no: int


class DongPhieuKhach(BaseModel):
    """``phai_tra`` = ``da_tra`` − phần dư + ``con_thieu`` + ``da_xoa_no``."""

    khoa: str
    ten: str
    #: Giá sau giảm giá trên phiếu.
    gia: int
    phai_tra: int
    da_tra: int
    con_thieu: int
    da_xoa_no: int
    vao_vi: int
    trang_thai: str
    #: ``null`` = không có bước làm (thuốc, vật tư, trả trước, gửi ví).
    da_xong: bool | None
    ghi_chu: list[str]


class LanTra(BaseModel):
    id: str
    luc: str
    nhan: str
    #: Âm = tiền hoàn lại khách.
    so_tien: int
    hinh_thuc: str
    trang_thai: str
    da_huy: bool
    cho_xac_minh: bool
    huy_luc: str | None
    ly_do: str | None
    nguoi: str | None


class PhieuKhach(BaseModel):
    visit_id: str
    ngay: str
    dong: list[DongPhieuKhach]
    lan_tra: list[LanTra]
    phai_tra: int
    da_tra: int
    con_thieu: int
    da_xoa_no: int
    vao_vi: int
    canh_bao: list[str]


class BienDong(BaseModel):
    id: str
    luc: str
    viec: str
    giai_thich: str | None
    visit_id: str | None
    ngay_kham: str | None
    nguoi: str | None
    chenh: BonSo
    #: Số dư của cả khách sau dòng này.
    sau: BonSo


class TranXem(BaseModel):
    dang_xem: int
    tong: int
    bi_cat: bool


class SoKhachRa(BaseModel):
    khach_id: str
    ten_khach: str | None
    ma_khach: str | None
    so_dien_thoai: str | None
    so_du: BonSo
    phieu: list[PhieuKhach]
    luot: TranXem
    bien_dong: list[BienDong]
    dong_so: TranXem


@router.get("/tai-chinh/so-khach/{clinic_patient_id}", response_model=SoKhachRa)
async def xem_so_khach(
    clinic_patient_id: str,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> SoKhachRa:
    return SoKhachRa.model_validate(
        await so_tien_cua_khach(pool, identity, khach=clinic_patient_id)
    )
