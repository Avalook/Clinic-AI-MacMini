"""Kế toán: đặt thuế suất GTGT theo nhóm / mặt hàng (cửa theo QUYỀN, không theo vai)."""

from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from clinicai.api.identity import StaffIdentity, get_current_identity
from clinicai.api.v1.routers.bao_cao_van_hanh import router as van_hanh_router
from clinicai.api.v1.routers.khach_khong_lam import router as khach_khong_lam_router
from clinicai.api.v1.routers.no_va_vi import router as no_va_vi_router
from clinicai.api.v1.routers.tai_chinh_bao_cao import router as bao_cao_router
from clinicai.api.v1.routers.tai_chinh_so_khach import router as so_khach_router
from clinicai.api.v1.routers.tai_chinh_tong_hop import router as tong_hop_router
from clinicai.api.v1.routers.tien_quay import router as tien_quay_router
from clinicai.core.database import get_db_pool
from clinicai.services.thue_suat_service import ThueSuatService

router = APIRouter()
# Nợ và ví khách (tài chính 3b) gắn dưới cửa kế toán: main.py đã chạm trần kích thước.
router.include_router(no_va_vi_router)
router.include_router(so_khach_router)
router.include_router(bao_cao_router)
router.include_router(tong_hop_router)
router.include_router(khach_khong_lam_router)
router.include_router(tien_quay_router)
router.include_router(van_hanh_router)


class DatThueRequest(BaseModel):
    """`thue_suat`: số % ("8", "8,5"), "KCT", "KKKNT"; rỗng = bỏ đặt."""

    thue_suat: str | None = Field(None, max_length=20)


class DatThueMatHangRequest(DatThueRequest):
    loai: str = Field(max_length=10)
    id: str = Field(max_length=64)


@router.get("/ke-toan/thue-suat")
async def xem_thue_suat(
    tim: str | None = Query(None, max_length=80),
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> dict[str, Any]:
    return await ThueSuatService(pool).xem(identity=identity, tim=tim)


@router.put("/ke-toan/thue-suat/nhom/{nhom}")
async def dat_thue_nhom(
    nhom: str,
    body: DatThueRequest,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> dict[str, Any]:
    return await ThueSuatService(pool).dat_nhom(
        identity=identity, nhom=nhom, thue_suat=body.thue_suat
    )


@router.put("/ke-toan/thue-suat/mat-hang")
async def dat_thue_mat_hang(
    body: DatThueMatHangRequest,
    identity: StaffIdentity = Depends(get_current_identity),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> dict[str, Any]:
    return await ThueSuatService(pool).dat_mat_hang(
        identity=identity, loai=body.loai, id_=body.id, thue_suat=body.thue_suat
    )
