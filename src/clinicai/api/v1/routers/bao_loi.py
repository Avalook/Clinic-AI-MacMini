"""Phiếu báo lỗi của nhân viên (03/12/2026) — router mỏng, luật ở
``services/bao_loi_service.py``.

Gửi (mọi nhân viên đăng nhập):  POST /bao-loi · POST /bao-loi/{id}/tep
Xem / xử lý (``ops.view``):     GET /ops/bao-loi · POST /ops/bao-loi/{id}/trang-thai
                                 GET /ops/bao-loi/tep/{tep_id} (có Range — tua video)
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from clinicai.api.identity import StaffIdentity, get_current_identity
from clinicai.core.database import get_db_pool
from clinicai.permissions.cua_quyen import cua_quyen
from clinicai.services.bao_loi_luat import luat_kieu_tep
from clinicai.services.bao_loi_service import BaoLoiService

router = APIRouter()
_XEM_GUARD = cua_quyen("ops.view")


class GuiPhieuIn(BaseModel):
    ho_ten: str | None = None
    vai_tro: str | None = None
    dang_lam: str | None = None
    kho_o_buoc: str | None = None
    anh_huong: str | None = None
    muc_do: str | None = None
    man_hinh: str | None = None
    trinh_duyet: str | None = None
    co_man: str | None = None
    so_tep_chon: int = 0


class MaOut(BaseModel):
    id: str


class TepOut(BaseModel):
    id: str
    loai: str


class TepPhieu(BaseModel):
    id: str
    loai: str
    mime: str
    ten_goc: str | None
    so_byte: int


class DongXuLy(BaseModel):
    trang_thai: str
    ghi_chu: str | None
    luc: str | None
    boi: str | None


class PhieuOut(BaseModel):
    id: str
    gui_luc: str | None
    ho_ten: str
    vai_tro: str
    tai_khoan: str | None
    dang_lam: str | None
    kho_o_buoc: str
    anh_huong: str | None
    muc_do: str
    muc_do_ten: str
    man_hinh: str | None
    trinh_duyet: str | None
    co_man: str | None
    so_tep_chon: int
    trang_thai: str
    trang_thai_ten: str
    trang_thai_truoc: str | None
    lich_su: list[DongXuLy]
    tep: list[TepPhieu]
    thieu_tep: int


class DanhSachOut(BaseModel):
    phieu: list[PhieuOut]


class DoiTrangThaiIn(BaseModel):
    trang_thai: Literal["moi", "dang_sua", "da_sua", "bo_qua"]
    ghi_chu: str | None = Field(default=None, max_length=4000)


class DoiTrangThaiOut(BaseModel):
    id: str
    trang_thai: str
    doi: bool


@router.post("/bao-loi", status_code=201, response_model=MaOut)
async def gui_phieu(
    body: GuiPhieuIn,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> MaOut:
    """Nhân viên gửi phiếu báo lỗi. Tệp tải sau, từng tệp một."""
    ra = await BaoLoiService(pool).gui(identity=identity, du_lieu=body.model_dump())
    return MaOut(**ra)


@router.post("/bao-loi/{phieu_id}/tep", status_code=201, response_model=TepOut)
async def them_tep(
    phieu_id: UUID,
    request: Request,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> TepOut:
    """Một ảnh/video cho phiếu của chính mình (multipart: file). Kiểu và trần
    100MB kiểm NGAY khi đang nhận; quyền kiểm trước khi đọc byte nào."""
    from clinicai.services.nhan_tep_luong import don_tep_tam, nhan_multipart

    svc = BaoLoiService(pool)
    await svc.kiem_cua_minh(identity=identity, phieu_id=str(phieu_id))
    _truong, tep = await nhan_multipart(request, luat_kieu=luat_kieu_tep)
    try:
        ra = await svc.them_tep(identity=identity, phieu_id=str(phieu_id), tep=tep)
    finally:
        await don_tep_tam(tep)
    return TepOut(**ra)


@router.get("/ops/bao-loi", response_model=DanhSachOut)
async def ds_phieu_bao_loi(
    response: Response,
    trang_thai: Literal["moi", "dang_sua", "da_sua", "bo_qua"] | None = Query(None),
    identity: StaffIdentity = Depends(_XEM_GUARD),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> DanhSachOut:
    response.headers["Cache-Control"] = "private, no-store"
    ds = await BaoLoiService(pool).phieu_theo_trang_thai(
        identity=identity, trang_thai=trang_thai
    )
    return DanhSachOut(phieu=[PhieuOut(**p) for p in ds])


@router.post("/ops/bao-loi/{phieu_id}/trang-thai", response_model=DoiTrangThaiOut)
async def xu_ly_phieu_bao_loi(
    phieu_id: UUID,
    body: DoiTrangThaiIn,
    identity: StaffIdentity = Depends(_XEM_GUARD),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> DoiTrangThaiOut:
    """Thêm một dòng sổ xử lý (hoàn tác = đổi về trạng thái trước)."""
    ra = await BaoLoiService(pool).ghi_xu_ly(
        identity=identity,
        phieu_id=str(phieu_id),
        trang_thai=body.trang_thai,
        ghi_chu=body.ghi_chu,
    )
    return DoiTrangThaiOut(**ra)


# Trả luồng byte (ảnh/video), không phải JSON — nên không có mô hình Pydantic.
@router.get("/ops/bao-loi/tep/{tep_id}", response_model=None)
async def xem_tep(
    tep_id: UUID,
    request: Request,
    identity: StaffIdentity = Depends(_XEM_GUARD),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> Response:
    """Nội dung ảnh/video, đọc theo mảnh có hạn giờ; hỗ trợ Range để tua video."""
    from clinicai.core.kho_tep import don_tren_kho
    from clinicai.services.media_service import phan_tich_range
    from clinicai.services.tep_ket_qua_service import doc_dan

    tep = await BaoLoiService(pool).mo_tep(identity=identity, tep_id=str(tep_id))
    so_byte = tep.so_byte
    headers = {
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Accept-Ranges": "bytes",
    }
    khoang = phan_tich_range(request.headers.get("range"), so_byte)
    if khoang is not None and khoang[0] > khoang[1]:
        await don_tren_kho(tep.f.close, viec=f"dong_tep:{tep.duong}", kho=tep.kho)
        return Response(
            status_code=416, headers={**headers, "Content-Range": f"bytes */{so_byte}"}
        )
    if khoang is None:
        dau, cuoi, ma = 0, so_byte - 1, 200
    else:
        dau, cuoi = khoang
        ma = 206
        headers["Content-Range"] = f"bytes {dau}-{cuoi}/{so_byte}"
    headers["Content-Length"] = str(cuoi - dau + 1)
    return StreamingResponse(
        doc_dan(tep, dau, cuoi), status_code=ma, media_type=tep.mime, headers=headers
    )
