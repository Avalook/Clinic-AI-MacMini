"""Dựng phiếu kiểm ĐẦU / CUỐI ca / ĐỘT XUẤT kiểu cũ cho test (08/12/2026).

Màn và API chỉ còn mở lần KIỂM KÊ (`services/kiem_ke/lan.mo_lan`); phiếu cũ vẫn nằm
trong dữ liệu thật và vẫn phải chốt / điều chỉnh / hoàn tác / lên báo cáo đúng, nên
test dựng chúng thẳng bằng SQL — giống hệt hàm `mo_phieu` cũ đã xoá khỏi máy chủ.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import hom_nay_vn
from clinicai.services import kiem_ke_ca_service as kk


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
