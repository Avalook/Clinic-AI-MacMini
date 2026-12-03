"""Kiểm đầu / cuối ca ĐẾM THEO LÔ (02/12/2026) — `kiem_ca_theo_lo`.

Mỗi bài ở một cơ sở riêng (fixture `co`). Lô nhập không tách kho → nằm ở QUẦY.
Bất biến ép ở Postgres: số đếm dòng thuốc = cộng số đếm các lô (trigger cuối giao dịch).
"""

from __future__ import annotations

# ruff: noqa: F811 — fixture q / co được import từ CP1 / G7.
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError, ValidationError
from clinicai.core.clock import hom_nay_vn
from clinicai.services import kiem_ke_ca_service as kk
from clinicai.services import lech_kiem_ke_service as lech
from clinicai.services.pharmacy_service import PharmacyService
from tests.services.test_kho_kiotviet_db import _thuoc_moi
from tests.services.test_kho_quay_db import Co, _nhap_kho, co  # noqa: F401
from tests.services.test_tien_thuoc_cp1_db import q  # noqa: F401

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

D = Decimal


async def _hai_lo(co: Co, duoi: str = "") -> tuple[str, str, str]:
    """Thuốc có hai lô quầy 10 + 20: A hết hạn SỚM hơn B (cách chia cũ trừ A trước).
    Mã lô duy nhất theo phòng khám → thuốc thứ hai trong bài cần `duoi`."""
    drug = await _thuoc_moi(co.q)
    han = hom_nay_vn() + timedelta(days=300)
    lo_a = await _nhap_kho(co, drug, 10, ma=f"LO-A{duoi}", han=han)
    lo_b = await _nhap_kho(
        co, drug, 20, ma=f"LO-B{duoi}", han=han + timedelta(days=300)
    )
    return drug, lo_a, lo_b


async def _mo(co: Co, loai: str = "CUOI") -> str:
    p = await kk.mo_phieu(
        co.q.pool, identity=co.ds, ngay=hom_nay_vn().isoformat(), ca="TOI", loai=loai
    )
    return str(p["id"])


async def _dem_lo(co: Co, pid: str, drug: str, **lo: Any) -> dict[str, Any]:
    return await kk.luu_dem(
        co.q.pool,
        identity=co.ds,
        phieu_id=pid,
        dong=[
            {"drug_catalog_id": drug, "don_vi": "viên", "drug_batch_id": k, "dem": v}
            for k, v in lo.items()
        ],
    )


async def _chot(co: Co, pid: str) -> dict[str, Any]:
    xem = await kk.xem_lech(co.q.pool, identity=co.ds, phieu_id=pid)
    return await kk.chot(
        co.q.pool,
        identity=co.ds,
        phieu_id=pid,
        ly_do_dong=[{**d, "ly_do": "Đếm lệch thật"} for d in xem["dong"]],
    )


async def _ton(co: Co, lo: str) -> Decimal:
    return D(
        str(
            await co.q.pool.fetchval(
                "SELECT quantity_on_hand FROM drug_batch WHERE id = $1::uuid", lo
            )
        )
    )


async def test_tong_dong_bang_cong_cac_lo_va_xoa_het_lo_thi_bo_dong(co: Co) -> None:
    drug, a, b = await _hai_lo(co)
    pid = await _mo(co)
    p = await _dem_lo(co, pid, drug, **{a: 7, b: 20})
    (dong,) = p["dong"]
    assert dong["dem"] == 27 and len(dong["lo"]) == 2
    assert [x["batch_code"] for x in dong["lo"]] == ["LO-A", "LO-B"]
    p = await _dem_lo(co, pid, drug, **{a: None, b: None})
    assert p["dong"] == []


async def test_lo_thua_lo_thieu_tong_khop_van_bat_ly_do_va_sua_dung_lo(co: Co) -> None:
    drug, a, b = await _hai_lo(co)
    pid = await _mo(co)
    await _dem_lo(co, pid, drug, **{a: 11, b: 19})  # tổng 30 = sổ 30
    xem = await kk.xem_lech(co.q.pool, identity=co.ds, phieu_id=pid)
    (d,) = xem["dong"]
    assert d["lech"] == 0 and {x["lech"] for x in d["lo"]} == {D(1), D(-1)}
    with pytest.raises(ValidationError, match="lý do"):
        await kk.chot(co.q.pool, identity=co.ds, phieu_id=pid, ly_do_dong=[])
    p = await _chot(co, pid)
    assert await _ton(co, a) == 11 and await _ton(co, b) == 19
    (dong,) = p["dong"]
    assert dong["ly_do"] == "Đếm lệch thật"
    assert {x["batch_code"]: x["lech"] for x in dong["lo"]} == {
        "LO-A": D(1),
        "LO-B": D(-1),
    }
    ds = await kk.danh_sach(co.q.pool, identity=co.ds, ngay=hom_nay_vn().isoformat())
    assert next(x for x in ds if x["id"] == pid)["so_lech"] == 1


async def test_thieu_o_lo_xa_han_chi_tru_dung_lo_ay(co: Co) -> None:
    """Cách chia cũ trừ lô gần hết hạn (A); đếm theo lô phải trừ đúng B."""
    drug, a, b = await _hai_lo(co)
    pid = await _mo(co)
    await _dem_lo(co, pid, drug, **{a: 10, b: 17})
    await _chot(co, pid)
    assert await _ton(co, a) == 10 and await _ton(co, b) == 17


async def test_lo_con_hang_chua_dem_thi_khong_chot_duoc(co: Co) -> None:
    drug, a, _b = await _hai_lo(co)
    pid = await _mo(co)
    await _dem_lo(co, pid, drug, **{a: 10})
    with pytest.raises(ValidationError, match="Còn lô chưa đếm: .* lô LO-B"):
        await kk.xem_lech(co.q.pool, identity=co.ds, phieu_id=pid)
    with pytest.raises(ValidationError, match="Còn lô chưa đếm"):
        await kk.chot(co.q.pool, identity=co.ds, phieu_id=pid, ly_do_dong=[])
    assert (
        await co.q.pool.fetchval("SELECT trang_thai FROM kiem_ke_ca WHERE id=$1", pid)
        == "NHAP"
    )


async def test_moi_lo_mot_moc_dem(co: Co) -> None:
    """Đếm A, bán 1 từ A, rồi mới đếm B: A không bị tính thừa (mốc của A là lúc
    gõ số A, không phải lúc gõ số cuối cùng của thuốc)."""
    drug, a, b = await _hai_lo(co)
    pid = await _mo(co)
    await _dem_lo(co, pid, drug, **{a: 10})
    async with co.q.pool.acquire() as conn, conn.transaction():
        await PharmacyService._ghi_so_trong(
            conn,
            identity=co.ds,
            drug_batch_id=a,
            txn_type="DISPENSE",
            quantity=D(-1),
            reason="bán sau lúc đếm",
            ref_type="test",
            ref_id=None,
        )
    await _dem_lo(co, pid, drug, **{b: 20})
    xem = await kk.xem_lech(co.q.pool, identity=co.ds, phieu_id=pid)
    assert xem["dong"] == []
    await _chot(co, pid)
    assert await _ton(co, a) == 9 and await _ton(co, b) == 20


async def test_lo_khong_thuoc_quay_cua_thuoc_thi_422_khong_ghi(co: Co) -> None:
    drug, a, _b = await _hai_lo(co)
    _khac, lo_khac, _ = await _hai_lo(co, "-K")  # lô của thuốc KHÁC
    pid = await _mo(co)
    with pytest.raises(ValidationError, match="không phải lô ở quầy"):
        await kk.luu_dem(
            co.q.pool,
            identity=co.ds,
            phieu_id=pid,
            dong=[
                {
                    "drug_catalog_id": drug,
                    "don_vi": "viên",
                    "drug_batch_id": a,
                    "dem": 1,
                },
                {
                    "drug_catalog_id": drug,
                    "don_vi": "viên",
                    "drug_batch_id": lo_khac,
                    "dem": 1,
                },
            ],
        )
    assert (await kk.doc_phieu(co.q.pool, identity=co.ds, phieu_id=pid))["dong"] == []


async def test_postgres_chan_tong_dong_lech_tong_lo(co: Co) -> None:
    drug, a, b = await _hai_lo(co)
    pid = await _mo(co)
    await _dem_lo(co, pid, drug, **{a: 10, b: 20})
    with pytest.raises(asyncpg.CheckViolationError):
        await co.q.pool.execute(
            "UPDATE kiem_ke_ca_dong SET dem = 5 WHERE kiem_ke_ca_id = $1::uuid", pid
        )


async def test_ghi_theo_thuoc_bo_so_theo_lo(co: Co) -> None:
    drug, a, b = await _hai_lo(co)
    pid = await _mo(co)
    await _dem_lo(co, pid, drug, **{a: 10, b: 20})
    p = await kk.luu_dem(
        co.q.pool,
        identity=co.ds,
        phieu_id=pid,
        dong=[{"drug_catalog_id": drug, "don_vi": "viên", "dem": 30}],
    )
    (dong,) = p["dong"]
    assert dong["dem"] == 30 and dong["lo"] == []


async def test_hoan_tac_tra_dung_tung_lo(co: Co) -> None:
    drug, a, b = await _hai_lo(co)
    pid = await _mo(co)
    await _dem_lo(co, pid, drug, **{a: 12, b: 18})
    await _chot(co, pid)
    assert await _ton(co, a) == 12 and await _ton(co, b) == 18
    await kk.hoan_tac_dieu_chinh(co.q.pool, identity=co.ds, phieu_id=pid)
    assert await _ton(co, a) == 10 and await _ton(co, b) == 20


async def _ban_sua(co: Co, drug: str, a: str, b: str) -> str:
    """Phiếu gốc đếm khớp 10 + 20, chốt, rồi mở bản sửa."""
    pid = await _mo(co)
    await _dem_lo(co, pid, drug, **{a: 10, b: 20})
    await _chot(co, pid)
    sua = await kk.sua_so_dem(co.q.pool, identity=co.ds, phieu_id=pid, ly_do="nhầm")
    return str(sua["id"])


async def test_ban_sua_chep_ca_so_tung_lo(co: Co) -> None:
    """03/12 prod: bản sửa chỉ chép tổng theo thuốc → màn mất lô / hạn, chốt không
    được. Bản sửa phải giống phiếu gốc: từng lô."""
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
    sua3 = str(
        (
            await kk.sua_so_dem(
                co.q.pool, identity=co.ds, phieu_id=sua2, ly_do="đếm lại lần 3"
            )
        )["id"]
    )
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


async def test_dung_so_cuoi_ca_truoc_chep_ca_so_tung_lo(co: Co) -> None:
    drug, a, b = await _hai_lo(co)
    truoc = await kk.mo_phieu(
        co.q.pool,
        identity=co.ds,
        ngay=(hom_nay_vn() - timedelta(days=1)).isoformat(),
        ca="TOI",
        loai="CUOI",
    )
    await _dem_lo(co, truoc["id"], drug, **{a: 10, b: 20})
    await _chot(co, truoc["id"])
    pid = await _mo(co, "DAU")
    p = await kk.dung_so_cuoi_ca_truoc(co.q.pool, identity=co.ds, phieu_id=pid)
    (dong,) = p["dong"]
    assert dong["dem"] == 30
    assert {x["batch_code"]: x["dem"] for x in dong["lo"]} == {
        "LO-A": D(10),
        "LO-B": D(20),
    }


async def test_sua_so_sau_cung_chan_dong_dem_theo_lo(co: Co) -> None:
    """ "Sửa số sau cùng" chia theo thuốc — với dòng đếm theo lô sẽ ghi sai lô → 409,
    sổ không đổi."""
    drug, a, b = await _hai_lo(co)
    pid = await _mo(co)
    await _dem_lo(co, pid, drug, **{a: 10, b: 17})
    await _chot(co, pid)
    dong_id = await co.q.pool.fetchval(
        "SELECT id::text FROM kiem_ke_ca_dong WHERE kiem_ke_ca_id = $1::uuid", pid
    )
    with pytest.raises(ConflictError, match="theo từng lô"):
        await lech.sua_so_sau_cung(
            co.q.pool,
            identity=co.ds,
            nguon="CA",
            dong_id=dong_id,
            so_moi=30,
            ly_do="Đếm lại",
        )
    assert await _ton(co, a) == 10 and await _ton(co, b) == 17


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
    sua = await kk.sua_so_dem(co.q.pool, identity=co.ds, phieu_id=pid, ly_do="nhầm")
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
