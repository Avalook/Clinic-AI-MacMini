"""Dựng dữ liệu kiểm kê KIỂU CŨ cho test (08/12/2026).

Màn và API chỉ còn mở lần KIỂM KÊ (`services/kiem_ke/lan.mo_lan`) và không còn "Sửa
số đếm" (sai thì kiểm lần mới, có lý do). Phiếu ĐẦU / CUỐI ca / ĐỘT XUẤT và bản sửa
cũ vẫn nằm trong dữ liệu thật và vẫn phải chốt / điều chỉnh / hoàn tác / lên báo cáo
đúng, nên test dựng chúng thẳng — giống hệt các hàm cũ đã xoá khỏi máy chủ.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import asyncpg

from clinicai.api.exceptions import ConflictError, ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import hom_nay_vn
from clinicai.services import kiem_ke_ca_service as kk
from clinicai.services.kiem_ca_ban_sua import chep_lo_ban_sua


async def sua_so_dem(
    pool: asyncpg.Pool, *, identity: StaffIdentity, phieu_id: Any, ly_do: Any
) -> dict[str, Any]:
    """Bản sửa kiểu cũ (hàm `kiem_ke.lan.sua_so_dem` đã xoá 08/12): thêm phiên bản
    mới cho lần đã chốt; còn điều chỉnh tồn mà chưa có lần kiểm sau thì phải hoàn
    tác trước; đã có lần kiểm sau thì CHỈ GHI SỐ (Postgres ép)."""
    pid = kk._doc_uuid(phieu_id, "Mã phiếu")
    ly = str(ly_do or "").strip()
    if not ly or len(ly) > 1000:
        raise ValidationError("Ghi lý do sửa số đếm (từ 1 đến 1000 ký tự).")
    async with pool.acquire() as conn, conn.transaction():
        p = await conn.fetchrow(
            "SELECT * FROM public.kiem_ke_ca WHERE id=$1::uuid FOR UPDATE", pid
        )
        assert p is not None
        if p["trang_thai"] != "CHOT":
            raise ConflictError("Phiếu chưa chốt — sửa trực tiếp số đếm rồi lưu.")
        moi = await conn.fetchval(
            "SELECT id::text FROM public.kiem_ke_ca WHERE phieu_truoc_id=$1::uuid", pid
        )
        if moi:
            return await kk._doc_phieu(conn, identity, moi)
        chi_ghi_so = bool(p["chi_ghi_so"])
        if p["dieu_chinh_luc"] is not None and p["hoan_tac_luc"] is None:
            if not await kk.bi_kiem_sau_chan(conn, identity, pid):
                raise ConflictError("Hoàn tác điều chỉnh tồn trước khi sửa số đếm.")
            chi_ghi_so = True
        moi = await conn.fetchval(
            "INSERT INTO public.kiem_ke_ca (clinic_id, location_id, ngay, ca, loai,"
            " tao_boi, phieu_truoc_id, phien_ban, ly_do_sua, chi_ghi_so) SELECT"
            " clinic_id, location_id, ngay, ca, loai, $2::uuid, id, phien_ban + 1,"
            " $3, $4 FROM public.kiem_ke_ca WHERE id = $1::uuid RETURNING id::text",
            pid,
            identity.staff_id,
            ly,
            chi_ghi_so,
        )
        await conn.execute(
            "INSERT INTO public.kiem_ke_ca_dong (clinic_id, kiem_ke_ca_id,"
            " drug_catalog_id, don_vi, dem, dem_luc, ly_do) SELECT clinic_id,"
            " $2::uuid, drug_catalog_id, don_vi, dem, dem_luc, ly_do"
            " FROM public.kiem_ke_ca_dong WHERE kiem_ke_ca_id=$1::uuid",
            pid,
            moi,
        )
        await chep_lo_ban_sua(conn, pid, moi)
        return await kk._doc_phieu(conn, identity, moi)


async def mo_phieu_cu(
    pool: asyncpg.Pool,
    *,
    identity: StaffIdentity,
    ca: str,
    loai: str,
    ngay: Any = None,
    ghi_chu: str | None = None,
) -> dict[str, Any]:
    d = (
        ngay
        if isinstance(ngay, date)
        else date.fromisoformat(str(ngay))
        if ngay
        else hom_nay_vn()
    )
    async with pool.acquire() as conn:
        pid = await conn.fetchval(
            "INSERT INTO public.kiem_ke_ca (clinic_id, location_id, ngay, ca, loai,"
            " ghi_chu, tao_boi) VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6, $7::uuid)"
            " ON CONFLICT (location_id, ngay, ca, loai) WHERE loai IN ('DAU', 'CUOI')"
            " AND phieu_truoc_id IS NULL DO NOTHING RETURNING id::text",
            identity.clinic_id,
            identity.location_id,
            d,
            ca,
            loai,
            ghi_chu,
            identity.staff_id,
        )
        moi = pid is not None
        if pid is None:
            pid = await conn.fetchval(
                "SELECT id::text FROM public.kiem_ke_ca WHERE location_id = $1::uuid"
                " AND ngay = $2 AND ca = $3 AND loai = $4 AND phieu_truoc_id IS NULL",
                identity.location_id,
                d,
                ca,
                loai,
            )
    return {**await kk.doc_phieu(pool, identity=identity, phieu_id=pid), "moi_mo": moi}
