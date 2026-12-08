"""Bản sửa (đính chính) phiếu kiểm ca giữ TỪNG LÔ như phiếu gốc (03/12/2026) —
`kiem_ca_ban_sua`.

Prod 03/12: bản sửa chỉ chép tổng theo thuốc → màn mất lô / hạn, bấm Chốt báo
"Chưa đếm thuốc nào". Mỗi bài ở một cơ sở riêng (fixture `co`).
"""

from __future__ import annotations

# ruff: noqa: F811 — fixture q / co được import từ CP1 / G7.
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from clinicai.api.exceptions import ValidationError
from clinicai.core.clock import hom_nay_vn
from clinicai.services import kiem_ke_ca_service as kk
from clinicai.services.kiem_ke import lan
from tests.services.test_kho_quay_db import Co, _nhap_kho, co  # noqa: F401
from tests.services.test_kiem_ca_theo_lo_db import _chot, _dem_lo, _hai_lo, _mo, _ton
from tests.services.test_tien_thuoc_cp1_db import q  # noqa: F401

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

D = Decimal


async def _ban_sua(co: Co, drug: str, a: str, b: str) -> str:
    """Phiếu gốc đếm khớp 10 + 20, chốt, rồi mở bản sửa."""
    pid = await _mo(co)
    await _dem_lo(co, pid, drug, **{a: 10, b: 20})
    await _chot(co, pid)
    sua = await lan.sua_so_dem(co.q.pool, identity=co.ds, phieu_id=pid, ly_do="nhầm")
    return str(sua["id"])


async def test_ban_sua_chep_ca_so_tung_lo(co: Co) -> None:
    drug, a, b = await _hai_lo(co)
    sua = await _ban_sua(co, drug, a, b)
    (dong,) = (await kk.doc_phieu(co.q.pool, identity=co.ds, phieu_id=sua))["dong"]
    assert dong["dem"] == 30
    assert {x["batch_code"]: x["dem"] for x in dong["lo"]} == {
        "LO-A": D(10),
        "LO-B": D(20),
    }


async def test_ban_sua_theo_lo_lech_vao_dung_lo(co: Co) -> None:
    """Sửa lô B (xa hạn) 20 → 18: chỉ B bị trừ. Cách chia theo thuốc cũ sẽ trừ A
    (gần hạn) — sai lô."""
    drug, a, b = await _hai_lo(co)
    sua = await _ban_sua(co, drug, a, b)
    await _dem_lo(co, sua, drug, **{a: 10, b: 18})
    xem = await kk.xem_lech(co.q.pool, identity=co.ds, phieu_id=sua)
    (d,) = xem["dong"]
    assert d["lech"] == -2
    assert {x["batch_code"]: x["lech"] for x in d["lo"]} == {
        "LO-A": D(0),
        "LO-B": D(-2),
    }
    p = await _chot(co, sua)
    assert await _ton(co, a) == 10 and await _ton(co, b) == 18
    (dong,) = p["dong"]
    assert {x["batch_code"]: x["lech"] for x in dong["lo"]} == {
        "LO-A": D(0),
        "LO-B": D(-2),
    }


async def test_ban_sua_lan_3_van_theo_lo(co: Co) -> None:
    """Gốc → bản sửa 2 (B 20→18, chốt, hoàn tác) → bản sửa 3: vẫn đủ lô, lệch so
    với sổ từng lô của bản LIỀN TRƯỚC, trừ đúng lô."""
    drug, a, b = await _hai_lo(co)
    sua2 = await _ban_sua(co, drug, a, b)
    await _dem_lo(co, sua2, drug, **{a: 10, b: 18})
    await _chot(co, sua2)
    assert await _ton(co, b) == 18
    await kk.hoan_tac_dieu_chinh(co.q.pool, identity=co.ds, phieu_id=sua2)
    assert await _ton(co, b) == 20
    moi = await lan.sua_so_dem(
        co.q.pool, identity=co.ds, phieu_id=sua2, ly_do="đếm lại lần 3"
    )
    sua3 = str(moi["id"])
    (dong,) = (await kk.doc_phieu(co.q.pool, identity=co.ds, phieu_id=sua3))["dong"]
    assert {x["batch_code"]: x["dem"] for x in dong["lo"]} == {
        "LO-A": D(10),
        "LO-B": D(18),
    }
    await _dem_lo(co, sua3, drug, **{a: 10, b: 19})
    p = await _chot(co, sua3)
    assert await _ton(co, a) == 10 and await _ton(co, b) == 19
    (dong,) = p["dong"]
    assert {x["batch_code"]: x["lech"] for x in dong["lo"]} == {
        "LO-A": D(0),
        "LO-B": D(-1),
    }


async def test_ban_sua_chi_sua_lo_cua_phieu_goc(co: Co) -> None:
    drug, a, b = await _hai_lo(co)
    sua = await _ban_sua(co, drug, a, b)
    lo_moi = await _nhap_kho(
        co, drug, 5, ma="LO-C", han=hom_nay_vn() + timedelta(days=900)
    )
    with pytest.raises(ValidationError, match="lô của phiếu gốc"):
        await _dem_lo(co, sua, drug, **{lo_moi: 5})
    with pytest.raises(ValidationError, match="giữ các dòng"):
        await _dem_lo(co, sua, drug, **{a: None})
    # Ghi theo THUỐC sẽ xoá lô rồi chia lệch theo luật gần hạn — chặn.
    with pytest.raises(ValidationError, match="đếm theo lô"):
        await kk.luu_dem(
            co.q.pool,
            identity=co.ds,
            phieu_id=sua,
            dong=[{"drug_catalog_id": drug, "don_vi": "viên", "dem": 30}],
        )
    (dong,) = (await kk.doc_phieu(co.q.pool, identity=co.ds, phieu_id=sua))["dong"]
    assert len(dong["lo"]) == 2


async def test_ban_sua_lo_da_ve_kho_khong_sua_so_kho(co: Co) -> None:
    """Lô B chuyển về kho sau phiếu gốc: bản sửa chốt lệch +2 ở B thì không cộng vào
    sổ kho, phần đó nằm ở `chua_ap` kèm câu chỉ cách xử lý."""
    drug, a, b = await _hai_lo(co)
    sua = await _ban_sua(co, drug, a, b)
    await _dem_lo(co, sua, drug, **{a: 10, b: 22})
    await co.q.pool.execute(
        "UPDATE drug_batch SET noi_chua = 'KHO' WHERE id = $1::uuid", b
    )
    p = await _chot(co, sua)
    assert await _ton(co, a) == 10 and await _ton(co, b) == 20
    (dong,) = p["dong"]
    assert dong["chua_ap"] == 2 and "chuyển khỏi quầy" in dong["chua_ap_ly_do"]


async def test_migration_chep_lo_cho_ban_sua_cu_dang_nhap(co: Co) -> None:
    """Bản sửa tạo trước 03/12 (0 lô): migration chép lô của phiếu gốc; chạy lại
    không đổi; dòng đã sửa tổng thì giữ theo thuốc."""
    sql = (
        Path(__file__).parents[3]
        / "supabase/migrations/20261203230000_ban_sua_kiem_ca_chep_lo.sql"
    ).read_text()
    drug, a, b = await _hai_lo(co)
    drug2, a2, b2 = await _hai_lo(co, "2")
    pid = await _mo(co)
    await _dem_lo(co, pid, drug, **{a: 10, b: 20})
    await _dem_lo(co, pid, drug2, **{a2: 10, b2: 20})
    await _chot(co, pid)
    sua = await lan.sua_so_dem(co.q.pool, identity=co.ds, phieu_id=pid, ly_do="nhầm")
    async with co.q.pool.acquire() as conn, conn.transaction():  # như bản sửa cũ
        await conn.execute(
            "DELETE FROM kiem_ke_ca_dong_lo WHERE kiem_ke_ca_id = $1::uuid", sua["id"]
        )
        await conn.execute(
            "UPDATE kiem_ke_ca_dong SET dem = 29 WHERE kiem_ke_ca_id = $1::uuid"
            " AND drug_catalog_id = $2::uuid",
            sua["id"],
            drug2,
        )
    await co.q.pool.execute(sql)
    await co.q.pool.execute(sql)
    p = await kk.doc_phieu(co.q.pool, identity=co.ds, phieu_id=sua["id"])
    assert {d["drug_catalog_id"]: len(d["lo"]) for d in p["dong"]} == {
        drug: 2,
        drug2: 0,
    }
