"""Tổng hợp tài chính một kỳ: ba khối + phương trình cân (kế hoạch 4.7). Mỏng."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

import asyncpg
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from clinicai.api.identity import StaffIdentity, get_current_identity
from clinicai.core.database import get_db_pool
from clinicai.services.tai_chinh.doc.tong_hop import tong_hop_tai_chinh

router = APIRouter()


class OTienKy(BaseModel):
    thu: int
    huy: int
    hoan: int
    thuc_thu: int


class NhomDoanhThu(BaseModel):
    gop: int
    giam_tru: int
    thuan: int


class DoanhThuKy(BaseModel):
    theo_nhom: dict[str, NhomDoanhThu]
    tong: NhomDoanhThu


class SoDuNghiaVu(BaseModel):
    vi: int
    nhan_truoc: int
    cho_hoan: int
    khach_no: int
    no_da_xoa: int


class NghiaVuKy(BaseModel):
    dau: SoDuNghiaVu
    cuoi: SoDuNghiaVu


class KhachLech(BaseModel):
    khach_id: str | None
    ten_khach: str | None
    ma_khach: str | None
    lech: int


class ChuaVaoSo(BaseModel):
    dang_cho: int  # máy đang ghi, xong trong chốc lát
    hong: int  # máy ghi lỗi, phải có người xử lý
    luot_dau_ky_hong: int  # lượt cũ chưa nạp được số đầu kỳ


class CanKy(BaseModel):
    khop: bool  # phép cân bằng 0 và không có việc hỏng
    tinh_trang: Literal["KHOP", "LECH", "CHUA_DU", "DANG_CHO"]
    chua_vao_so: ChuaVaoSo
    tong_lech: int
    so_khach_lech: int
    khach_lech: list[KhachLech]


class TongHopKy(BaseModel):
    tu: str
    den: str
    so_tu: datetime | None = None  # kỳ có phần trước giờ bật sổ → giờ bật sổ
    dong_tien: OTienKy
    doanh_thu: DoanhThuKy
    nghia_vu: NghiaVuKy
    can: CanKy


@router.get("/tai-chinh/tong-hop", response_model=TongHopKy)
async def xem_tong_hop(
    tu: str | None = Query(None, max_length=40),
    den: str | None = Query(None, max_length=40),
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> TongHopKy:
    """Rác / rỗng = hôm nay; quá 92 ngày hoặc ``tu > den`` → 422."""
    kq = await tong_hop_tai_chinh(pool, identity, tu=tu, den=den)
    return TongHopKy.model_validate(kq)
