"""Đóng nợ "đã giao, chưa gắn lô" (Tuyền chốt 02/12/2026, cách B).

Prod còn 19 dòng nợ cũ (`thuoc_giao_chua_gan_lo`): khách đã mang thuốc về, tiền đã
thu, nhưng không truy được lô nào — không bắt nhân viên gán lô bịa. Migration
`20261202150000_dong_no_cho_gan_lo.sql` ĐÓNG các dòng ấy một lần (`dong_no_luc`,
`dong_no_ly_do`): số đã giao của dòng đơn giữ nguyên, không ghi sổ kho, nhưng máy
THÔI coi là nợ — không trừ vào hàng nhập sau, không đòi gán lô, kiểm ca không cộng bù.
Mọi chỗ đọc "nợ đang mở" đi qua MỘT view `thuoc_giao_no_mo`.

Test đóng bằng đúng câu UPDATE migration dùng (`_dong_no`).
"""

# ruff: noqa: F811 — fixture `q` được IMPORT từ CP1.

from __future__ import annotations

from datetime import timedelta

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.services.kiem_ke_ca_service import (
    giao_chua_gan_lo_theo_don_vi,
    giao_chua_gan_lo_theo_thuoc,
    phat_sinh_sau_dem,
)
from clinicai.services.pharmacy_service import PharmacyService
from clinicai.services.thuoc.het_hang import doc_hang_ban_duoc
from tests.services.test_giao_thuoc_khong_lo_db import (
    _cho,
    _dong,
    _kha_dung,
    _no,
    _thu_roi_het,
)
from tests.services.test_tien_thuoc_cp1_db import Quay, _nhap_lo, q  # noqa: F401
from tests.services.test_tien_thuoc_cp3_db import (
    _dong_da_xac_dinh,
    _huy_phieu,
    _ton,
)

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

LY_DO = "Đã bán, đã thu tiền, không truy được lô"


@pytest.fixture(autouse=True)
def _che_do_prod(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "0")
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0")


async def _dong_no(q: Quay, dong_id: str, ly_do: str | None = LY_DO) -> None:
    # Đúng câu migration dùng cho 19 dòng prod.
    await q.pool.execute(
        "UPDATE thuoc_giao_chua_gan_lo SET dong_no_luc = now(), dong_no_ly_do = $2"
        " WHERE id = $1::uuid AND drug_batch_id IS NULL AND huy_luc IS NULL",
        dong_id,
        ly_do,
    )


async def _mo_lai(q: Quay, dong_id: str) -> None:
    # Câu đảo ghi trong migration.
    await q.pool.execute(
        "UPDATE thuoc_giao_chua_gan_lo SET dong_no_luc = NULL, dong_no_boi = NULL,"
        " dong_no_ly_do = NULL WHERE id = $1::uuid",
        dong_id,
    )


async def _co_so(q: Quay) -> str:
    return str(
        await q.pool.fetchval(
            "SELECT public.co_so_cua_luot($1::uuid, $2::uuid)",
            q.duoc_si.clinic_id,
            q.visit_id,
        )
    )


async def _no_mo(q: Quay, rx: str, so: int) -> tuple[str, str, str]:
    """Nợ cũ `so` đơn vị + một lô mới 30 → (rx, lô, id dòng nợ)."""
    drug = str(
        await q.pool.fetchval(
            "SELECT drug_catalog_id::text FROM prescription WHERE id = $1::uuid", rx
        )
    )
    await _thu_roi_het(q, drug)
    await _no(q, rx, so)
    lo = await _nhap_lo(q, drug, 30)
    dong = next(d for d in await _cho(q) if d["prescription_id"] == rx)
    return drug, lo, dong["id"]


async def test_dong_no_thoi_tru_hang_nhap_sau_va_giu_so_da_giao(q: Quay) -> None:
    rx, _ = await _dong_da_xac_dinh(q, 8)
    drug, lo, dong_id = await _no_mo(q, rx, 8)
    assert await _kha_dung(q, lo) == (22, 8), "trước khi đóng: nợ ăn hàng mới"

    await _dong_no(q, dong_id)

    assert await _kha_dung(q, lo) == (30, 0)
    assert await _ton(q, lo) == 30, "đóng nợ không ghi sổ kho"
    assert (await _dong(q, rx))["dispensed_qty"] == 8, "khách đã mang về — giữ"
    assert dong_id not in {d["id"] for d in await _cho(q)}
    async with q.pool.acquire() as conn:
        ton = await doc_hang_ban_duoc(
            conn, q.duoc_si.clinic_id, [(await _co_so(q), drug)]
        )
    assert not ton[(await _co_so(q), drug)].giu, "còn bán được không trừ nợ đã đóng"


async def test_dong_no_roi_khong_gan_lo_duoc(q: Quay) -> None:
    rx, _ = await _dong_da_xac_dinh(q, 8)
    _, lo, dong_id = await _no_mo(q, rx, 8)
    await _dong_no(q, dong_id)
    with pytest.raises(ConflictError, match="đã đóng nợ"):
        await PharmacyService(q.pool).gan_lo_da_giao(
            identity=q.duoc_si, dong_id=dong_id, drug_batch_id=lo
        )
    assert await _ton(q, lo) == 30


async def test_hoan_tac_lan_thu_khong_dung_dong_da_dong(q: Quay) -> None:
    rx, drug = await _dong_da_xac_dinh(q, 3)
    lan = await _thu_roi_het(q, drug)
    await _no(q, rx, 3)
    dong_id = next(d for d in await _cho(q) if d["prescription_id"] == rx)["id"]
    await _dong_no(q, dong_id)
    await _huy_phieu(q, lan["payment_cycle_id"])
    r = await q.pool.fetchrow(
        "SELECT dong_no_luc, huy_luc FROM thuoc_giao_chua_gan_lo WHERE id = $1::uuid",
        dong_id,
    )
    assert r["dong_no_luc"] is not None and r["huy_luc"] is None


async def test_kiem_ca_thoi_cong_bu_no_da_dong_nhung_moc_cu_van_tinh(q: Quay) -> None:
    rx, _ = await _dong_da_xac_dinh(q, 8)
    drug, _, dong_id = await _no_mo(q, rx, 8)
    co_so = await _co_so(q)
    async with q.pool.acquire() as conn:
        # DB test dùng chung phòng khám với bài khác → chỉ xét thuốc của bài này.
        (khoa,) = [
            k
            for k in await giao_chua_gan_lo_theo_don_vi(
                conn, clinic_id=q.duoc_si.clinic_id, location_id=co_so
            )
            if k[0] == drug
        ]
    moc_truoc = await q.pool.fetchval("SELECT now()")
    await _dong_no(q, dong_id)
    moc_sau = moc_truoc + timedelta(hours=1)
    async with q.pool.acquire() as conn:
        cid = q.duoc_si.clinic_id
        assert drug not in await giao_chua_gan_lo_theo_thuoc(
            conn, clinic_id=cid, location_id=None
        )
        assert khoa not in await giao_chua_gan_lo_theo_don_vi(
            conn, clinic_id=cid, location_id=co_so
        )
        _, cho = await phat_sinh_sau_dem(
            conn, clinic_id=cid, location_id=co_so, moc={khoa: moc_truoc}
        )
        assert cho == {khoa: 8}, "đếm TRƯỚC lúc đóng: kệ đã thiếu 8 — vẫn tính"
        _, cho = await phat_sinh_sau_dem(
            conn, clinic_id=cid, location_id=co_so, moc={khoa: moc_sau}
        )
        assert not cho, "đếm SAU lúc đóng: không còn nợ để cộng bù"


async def test_mo_lai_bang_cau_dao_ve_nhu_cu(q: Quay) -> None:
    rx, _ = await _dong_da_xac_dinh(q, 8)
    _, lo, dong_id = await _no_mo(q, rx, 8)
    await _dong_no(q, dong_id)
    await _mo_lai(q, dong_id)
    assert await _kha_dung(q, lo) == (22, 8)
    assert dong_id in {d["id"] for d in await _cho(q)}


async def test_csdl_chan_dong_no_sai(q: Quay) -> None:
    rx, _ = await _dong_da_xac_dinh(q, 8)
    _, lo, dong_id = await _no_mo(q, rx, 8)
    with pytest.raises(asyncpg.CheckViolationError):
        await _dong_no(q, dong_id, ly_do="  ")
    await PharmacyService(q.pool).gan_lo_da_giao(
        identity=q.duoc_si, dong_id=dong_id, drug_batch_id=lo
    )
    with pytest.raises(asyncpg.CheckViolationError):
        # Dòng đã gán lô: không được đóng nợ (sổ đã trừ rồi).
        await q.pool.execute(
            "UPDATE thuoc_giao_chua_gan_lo SET dong_no_luc = now(),"
            " dong_no_ly_do = $2 WHERE id = $1::uuid",
            dong_id,
            LY_DO,
        )
