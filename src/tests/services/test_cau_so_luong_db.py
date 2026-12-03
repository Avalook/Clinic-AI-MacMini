"""Câu "liều × ngày = N viên → M hộp (1 hộp = 60 viên, dư …)" đi đúng đường màn gọi.

Ca Besuto (Tuyền 03/12/2026): Danh mục & giá khai đơn vị mẹ "hộp", đơn vị con "viên",
1 hộp = 60 viên; quầy chỉ bán hộp. Bàn khám kê 1 viên × 10 ngày → máy ghi 1 hộp, và
đường ĐỌC đơn (router bàn khám → `gan_cach_tinh`) trả câu cho màn — màn không tự nhân.
"""

from __future__ import annotations

import asyncpg
import pytest

from clinicai.services.phieu_kham_service import PhieuKhamService, kiem_quyen_core
from clinicai.services.thuoc.cach_dung_db import gan_cach_tinh
from tests.services.test_phieu_kham_db import CLINIC, _nguoi, pool  # noqa: F401
from tests.services.test_thuoc_cach_dung_db import _luot, _thuoc

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def test_danh_muc_hop_vien_60_ra_cau_cho_ban_kham(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    async with pool.acquire() as conn:
        bs = await _nguoi(conn, "DOCTOR")
        luot = await _luot(conn, bs)
        t = await _thuoc(conn, "Besuto thử", "hộp", 750000)
        await conn.execute(
            "UPDATE drug_catalog SET don_vi_con = 'viên', so_lieu_moi_don_vi_goc = 60"
            " WHERE id = $1::uuid",
            t,
        )
    svc = PhieuKhamService(pool, kiem_quyen=kiem_quyen_core)
    ke = {"drug_catalog_id": t, "drug_name": "Besuto", "quantity": "",
          "lieu_ngay": "1", "so_ngay": "10"}  # fmt: skip
    tay = {"drug_catalog_id": t, "drug_name": "Besuto B", "quantity": "2 hộp"}
    await svc.luu_don_thuoc(
        visit_id=luot["visit"], dong=[ke, tay], ly_do=None, identity=bs
    )
    dong = await svc.doc_don_thuoc(visit_id=luot["visit"], identity=bs)
    ra = await gan_cach_tinh(pool, CLINIC, dong)
    [lieu] = [d for d in ra if d["lieu_ngay"]]
    [go_tay] = [d for d in ra if not d["lieu_ngay"]]

    assert (lieu["quantity"], go_tay["quantity"]) == ("1 hộp", "2 hộp")
    assert lieu["so_luong_cach_tinh"] == (
        "1 viên × 10 ngày = 10 viên → 1 hộp (1 hộp = 60 viên, dư 50 viên)"
    )
    # Dòng gõ tay số lượng (không liều × ngày): không có câu.
    assert go_tay["so_luong_cach_tinh"] is None
