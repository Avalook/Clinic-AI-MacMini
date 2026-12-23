"""Màn Báo cáo tài chính: ba khối của kỳ và truy ngược xuống dòng nguồn. Mỏng —
luật ở ``services/tai_chinh/doc``. Ngày rác / rỗng = hôm nay; quá 92 ngày → 422."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

import asyncpg
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from clinicai.api.identity import StaffIdentity, get_current_identity
from clinicai.api.v1.routers.tai_chinh_tong_hop import NhomDoanhThu, OTienKy, TongHopKy
from clinicai.core.database import get_db_pool
from clinicai.services.tai_chinh.doc import truy_nguon, truy_nguon_tien

router = APIRouter(prefix="/tai-chinh/bao-cao")


class DichVuKy(NhomDoanhThu):
    khoa: str
    nhom: str
    ten: str
    so_lan: int
    so_lan_dao: int


class TienHinhThuc(OTienKy):
    ma: str
    ten: str


class TienTaiKhoan(OTienKy):
    id: str | None
    ten: str


class ODoanhThu(BaseModel):
    """gia_goc − giam_gia − tra_lai = thuan."""

    gia_goc: int
    giam_gia: int
    tra_lai: int
    thuan: int


class GiaGocKy(BaseModel):
    theo_nhom: dict[str, ODoanhThu]
    tong: ODoanhThu


class SoTienSoLuong(BaseModel):
    so_tien: int
    so_luong: int


class OThuNgan(BaseModel):
    thu: SoTienSoLuong
    ra: SoTienSoLuong
    thuc_thu: SoTienSoLuong


class CotThuNgan(BaseModel):
    """``hinh_thuc`` rỗng = cột Tổng."""

    hinh_thuc: str | None
    tai_khoan: str | None
    ten: str


class DongThuNgan(BaseModel):
    nguoi_id: str | None
    ten: str
    vi_tri: list[str]
    o: list[OThuNgan]


class BangThuNgan(BaseModel):
    """``o`` và ``tong`` cùng thứ tự với ``cot``. ``don_vi``: đếm khách hay đơn."""

    loai: str
    ten: str
    don_vi: str
    cot: list[CotThuNgan]
    dong: list[DongThuNgan]
    tong: list[OThuNgan]


class BaoCaoTaiChinh(TongHopKy):
    gia_goc: GiaGocKy
    theo_thu_ngan: list[BangThuNgan]
    no_thu_duoc: int
    theo_dich_vu: list[DichVuKy]
    khop_dich_vu: bool
    theo_hinh_thuc: list[TienHinhThuc]
    theo_tai_khoan: list[TienTaiKhoan]


class Khach(BaseModel):
    khach_id: str | None
    ten_khach: str | None
    ma_khach: str | None


class DongChot(Khach):
    id: str
    luc: datetime
    ten: str | None
    visit_id: str
    so_tien: int | None
    tinh_trang: str


class DanhSach(BaseModel):
    """``tong`` và ``so_dong`` tính đủ; ``bi_cat`` = danh sách không hiện hết."""

    tong: int
    so_dong: int
    bi_cat: bool


class KhoiChot(DanhSach):
    so_chua_gia: int
    dong: list[DongChot]


class DaChot(BaseModel):
    tu: str
    den: str
    chot_moi: KhoiChot
    chua_lam: KhoiChot


class DongDoanhThu(Khach):
    luc: datetime
    loai: str
    nhan: str
    dich_vu: str
    so_tien: int
    su_kien: str | None
    visit_id: str


class DongCuaDichVu(DanhSach):
    ten: str | None
    dong: list[DongDoanhThu]


class PhanNghiaVu(BaseModel):
    nguon: str
    visit_id: str | None
    luc: datetime
    su_kien: str | None
    so_tien: int


class KhachNghiaVu(Khach):
    so_tien: int
    luc: datetime
    cac_phan: list[PhanNghiaVu]


class DanhSachNghiaVu(DanhSach):
    dong: list[KhachNghiaVu]


class DongTien(Khach):
    luc: datetime
    loai: str
    nhan: str
    so_tien: int
    hinh_thuc: str
    tai_khoan: str | None
    phieu_id: str
    #: Chỉ khoản hoàn tiền có; ``phieu_id`` khi ấy là phiếu thu gốc.
    phieu_hoan_id: str | None
    visit_id: str | None


class DanhSachTien(DanhSach):
    dong: list[DongTien]


#: ``Annotated`` chứ không phải ``= Query(...)`` dùng chung: FastAPI ghi tên URL vào đối
#: tượng ``Query``, dùng chung một cái cho ``tu`` và ``den`` thì ``den`` đọc của ``tu``.
NgayHoi = Annotated[str | None, Query(max_length=40)]


@router.get("", response_model=BaoCaoTaiChinh)
async def xem_bao_cao_tai_chinh(
    tu: NgayHoi = None,
    den: NgayHoi = None,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> BaoCaoTaiChinh:
    kq = await truy_nguon.bao_cao_tai_chinh(pool, identity, tu=tu, den=den)
    return BaoCaoTaiChinh.model_validate(kq)


@router.get("/da-chot", response_model=DaChot)
async def xem_da_chot(
    tu: NgayHoi = None,
    den: NgayHoi = None,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> DaChot:
    """``chua_lam`` là số BÂY GIỜ, không theo ``tu`` / ``den``."""
    kq = await truy_nguon.bao_cao_da_chot(pool, identity, tu=tu, den=den)
    return DaChot.model_validate(kq)


@router.get("/dich-vu", response_model=DongCuaDichVu)
async def xem_dong_cua_dich_vu(
    khoa: str = Query("", max_length=400),
    tu: NgayHoi = None,
    den: NgayHoi = None,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> DongCuaDichVu:
    kq = await truy_nguon.dong_cua_dich_vu(pool, identity, tu=tu, den=den, khoa=khoa)
    return DongCuaDichVu.model_validate(kq)


@router.get("/doanh-thu", response_model=DongCuaDichVu)
async def xem_dong_cua_o_doanh_thu(
    o: str = Query("", max_length=40),
    nhom: str = Query("", max_length=40),
    tu: NgayHoi = None,
    den: NgayHoi = None,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> DongCuaDichVu:
    """``o``: gia_goc | giam_gia | tra_lai | thuan; ``nhom`` rỗng = mọi nhóm."""
    kq = await truy_nguon.dong_cua_o_doanh_thu(
        pool, identity, tu=tu, den=den, o=o, nhom=nhom
    )
    return DongCuaDichVu.model_validate(kq)


@router.get("/nghia-vu", response_model=DanhSachNghiaVu)
async def xem_khach_nghia_vu(
    o: str = Query("", max_length=40),
    moc: str = Query("cuoi", max_length=10),
    tu: NgayHoi = None,
    den: NgayHoi = None,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> DanhSachNghiaVu:
    kq = await truy_nguon.khach_nghia_vu(pool, identity, tu=tu, den=den, o=o, moc=moc)
    return DanhSachNghiaVu.model_validate(kq)


@router.get("/tien", response_model=DanhSachTien)
async def xem_dong_cua_o_tien(
    o: str = Query("", max_length=40),
    hinh_thuc: str | None = Query(None, max_length=40),
    tai_khoan: str | None = Query(None, max_length=40),
    loai: str | None = Query(None, max_length=20),
    nguoi: str | None = Query(None, max_length=40),
    tu: NgayHoi = None,
    den: NgayHoi = None,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> DanhSachTien:
    """``tai_khoan`` / ``nguoi`` rỗng (có gửi) = chưa rõ tài khoản / người thu."""
    kq = await truy_nguon_tien.dong_cua_o_tien(
        pool,
        identity,
        tu=tu,
        den=den,
        o=o,
        hinh_thuc=hinh_thuc,
        tai_khoan=tai_khoan,
        loai=loai,
        nguoi=nguoi,
    )
    return DanhSachTien.model_validate(kq)
