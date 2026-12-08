"""Khách trả thuốc ở QUẦY → tab Khách trả thuốc (Tuyền duyệt 03/12/2026, chuyển 08/12;
docs/KE-HOACH-KHACH-TRA-THUOC.md). Router mỏng: luật ở `services/khach_tra_thuoc/`.
Gắn vào router `pharmacy` (cùng tiền tố, cùng cửa quyền)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, Query
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

from clinicai.api.idempotency import (
    IdempotencyGuard,
    idempotency_guard,
    tra_khoa_neu_bi_tu_choi,
)
from clinicai.api.identity import StaffIdentity
from clinicai.core.database import get_db_pool
from clinicai.permissions.cua_kho_quay import cua_quay
from clinicai.permissions.cua_quyen import cua_quyen
from clinicai.services.khach_tra_thuoc import doc, ghi, hoan_tac, kiem

router = APIRouter()
# Khách trả thuốc là việc của QUẦY: người trực quầy trong ca, hoặc Thủ kho.
_GHI = cua_quay
_DOC = cua_quyen("pharmacy.view", "pharmacy.dispense")
_GOC = "/pharmacy/khach-tra-thuoc"


class Khach(BaseModel):
    clinic_patient_id: str
    full_name: str | None = None
    patient_code: str | None = None
    phone_primary: str | None = None
    birth_year: int | None = None
    gender: str | None = None


class TimKhachKq(BaseModel):
    items: list[Khach]


@router.get(f"{_GOC}/tim-khach", response_model=TimKhachKq)
async def cua_tim_khach_tra(
    q: str = Query(default="", max_length=100),
    identity: StaffIdentity = Depends(_DOC),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> dict[str, Any]:
    return await doc.tim_khach_tra(pool, identity=identity, q=q)


class DongDaGiao(BaseModel):
    dispense_txn_id: str
    visit_id: str
    giao_luc: datetime
    ten: str
    lo: str
    noi_chua: str | None = None
    don_vi: str | None = None
    da_giao: Decimal
    da_tra: Decimal
    con_tra: Decimal
    da_tra_het: bool
    # None = thiếu hệ số đổi đơn vị lô ↔ đơn vị bán (màn hiện "—").
    tien: int | None = None


class PhieuThuDaGiao(BaseModel):
    # None = nhóm "Không có phiếu thu" (nợ, giao tay, dòng trước 19/09).
    id: str | None = None
    ma: str
    luc: datetime
    tong: int | None = None
    con_tra_duoc: bool
    dong: list[DongDaGiao]


class KhachDon(BaseModel):
    full_name: str | None = None
    phone_primary: str | None = None
    patient_code: str | None = None


class DonDaGiaoKq(BaseModel):
    khach: KhachDon
    tach_kho_quay: bool
    phieu: list[PhieuThuDaGiao]


@router.get(f"{_GOC}/don", response_model=DonDaGiaoKq)
async def cua_thuoc_da_giao(
    clinic_patient_id: UUID,
    identity: StaffIdentity = Depends(_DOC),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> dict[str, Any]:
    """Thuốc đã giao cho khách trong 180 ngày, mỗi lần giao một lô một dòng."""
    return await doc.thuoc_da_giao(
        pool, identity=identity, clinic_patient_id=str(clinic_patient_id)
    )


class DongTra(BaseModel):
    dispense_txn_id: UUID
    # Any: luật đọc số ở service, rác / 0 → bỏ dòng, không 422 khó hiểu.
    so_luong: Any = None


class PhieuTraBody(BaseModel):
    clinic_patient_id: UUID
    noi_ve: str | None = Field(default=None, max_length=10)
    dong: list[DongTra] = Field(max_length=kiem.TOI_DA_DONG)


class DongXemTruoc(BaseModel):
    dispense_txn_id: str
    so_luong: Decimal
    tien: int | None = None
    ly_do: str
    loi: str | None = None


class XemTruocKq(BaseModel):
    dong: list[DongXemTruoc]
    tong_tien: int
    co_loi: bool


def _dong_gui(body: PhieuTraBody) -> list[dict[str, Any]]:
    return [d.model_dump(mode="json") for d in body.dong]


@router.post(f"{_GOC}/xem-truoc", response_model=XemTruocKq)
async def cua_xem_truoc_tra(
    body: PhieuTraBody,
    identity: StaffIdentity = Depends(_GHI),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> dict[str, Any]:
    """Tiền trả lại + lý do theo khuôn từng dòng, chưa ghi gì. Trả vượt → `loi`."""
    return await kiem.xem_truoc_tra(
        pool,
        identity=identity,
        clinic_patient_id=str(body.clinic_patient_id),
        noi_ve=body.noi_ve,
        dong=_dong_gui(body),
    )


class GhiKq(BaseModel):
    ok: bool
    id: str
    ma_phieu: str
    loai: str
    gui_lai: bool
    tong_tien: int | None = None


@router.post(f"{_GOC}/ghi", status_code=201, response_model=GhiKq)
async def cua_ghi_phieu_hoan(
    body: PhieuTraBody,
    identity: StaffIdentity = Depends(_GHI),
    pool: asyncpg.Pool = Depends(get_db_pool),
    idem: IdempotencyGuard = Depends(idempotency_guard),
) -> dict[str, Any]:
    """Ghi phiếu khách trả (HT-…). Bắt buộc `Idempotency-Key`."""
    khoa = idem.key
    idem = await idem.acquire(pool, actor_id=identity.auth_user_id)
    if idem.is_replay:
        return idem.cached_response  # type: ignore[return-value]
    async with tra_khoa_neu_bi_tu_choi(idem, pool):
        ket_qua: dict[str, Any] = jsonable_encoder(
            await ghi.ghi_phieu_hoan(
                pool,
                identity=identity,
                khoa_gui=khoa,
                clinic_patient_id=str(body.clinic_patient_id),
                noi_ve=body.noi_ve,
                dong=_dong_gui(body),
            )
        )
        await idem.save(pool, ket_qua, status_code=201)
    return ket_qua


class HoanTacBody(BaseModel):
    phieu_id: UUID
    ly_do: str = Field(max_length=500)


@router.post(f"{_GOC}/hoan-tac", status_code=201, response_model=GhiKq)
async def cua_hoan_tac_phieu_hoan(
    body: HoanTacBody,
    identity: StaffIdentity = Depends(_GHI),
    pool: asyncpg.Pool = Depends(get_db_pool),
    idem: IdempotencyGuard = Depends(idempotency_guard),
) -> dict[str, Any]:
    """Hoàn tác phiếu khách trả (mỗi phiếu một lần, bắt lý do)."""
    khoa = idem.key
    idem = await idem.acquire(pool, actor_id=identity.auth_user_id)
    if idem.is_replay:
        return idem.cached_response  # type: ignore[return-value]
    async with tra_khoa_neu_bi_tu_choi(idem, pool):
        ket_qua: dict[str, Any] = jsonable_encoder(
            await hoan_tac.hoan_tac_phieu_hoan(
                pool,
                identity=identity,
                khoa_gui=khoa,
                phieu_id=str(body.phieu_id),
                ly_do=body.ly_do,
            )
        )
        await idem.save(pool, ket_qua, status_code=201)
    return ket_qua


class DongPhieu(BaseModel):
    drug_return_id: str
    ten: str | None = None
    bien_the: str | None = None
    lo: str
    don_vi: str | None = None
    so_luong: Decimal
    tien: int | None = None
    visit_id: str
    giao_luc: datetime | None = None


class Phieu(BaseModel):
    id: str
    ma_phieu: str
    tao_luc: datetime
    noi_ve: str | None = None
    ly_do: str | None = None
    hoan_tac_cua: str | None = None
    nguoi_tao: str | None = None
    khach: str | None = None
    sdt: str | None = None
    da_hoan_tac: bool
    tong_tien: int
    dong: list[DongPhieu]


class DanhSachPhieuKq(BaseModel):
    items: list[Phieu]


@router.get(f"{_GOC}/phieu", response_model=DanhSachPhieuKq)
async def cua_danh_sach_phieu_hoan(
    identity: StaffIdentity = Depends(_DOC),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> dict[str, Any]:
    """Phiếu khách trả gần nhất — nút gạt ở "Phiếu nhập đã lưu"."""
    return {"items": await doc.danh_sach_phieu_hoan(pool, identity=identity)}


@router.get(f"{_GOC}/phieu-cua-khach", response_model=DanhSachPhieuKq)
async def cua_phieu_hoan_cua_khach(
    clinic_patient_id: UUID,
    identity: StaffIdentity = Depends(_DOC),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> dict[str, Any]:
    """Phiếu hoàn thuốc của một khách — màn Danh sách bệnh nhân."""
    items = await doc.phieu_hoan_cua_khach(
        pool, identity=identity, clinic_patient_id=str(clinic_patient_id)
    )
    return {"items": items}


@router.get(f"{_GOC}/phieu-in", response_model=DanhSachPhieuKq)
async def cua_phieu_hoan_de_in(
    phieu_id: UUID | None = None,
    visit_id: UUID | None = None,
    identity: StaffIdentity = Depends(_DOC),
    pool: asyncpg.Pool = Depends(get_db_pool),
) -> dict[str, Any]:
    """Phiếu hoàn thuốc để in: một phiếu, hoặc mọi phiếu còn hiệu lực của lượt."""
    return {
        "items": await doc.phieu_hoan_de_in(
            pool,
            identity=identity,
            phieu_id=str(phieu_id) if phieu_id else None,
            visit_id=str(visit_id) if visit_id else None,
        )
    }
