"""Huỷ phiếu thu thuốc / Hoàn tác giao sau khi khách trả thuốc (24/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_huy_thuoc_sau_khach_tra_db.py

Mỗi ca chạy ở cả hai chế độ: bán không gắn lô (mặc định) và bắt buộc chọn lô.
"""

# ruff: noqa: F811 — fixture q được import từ CP1.

from __future__ import annotations

import asyncio
import os
import uuid
from typing import Any
from unittest.mock import AsyncMock

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.services.khach_tra_thuoc import hoan_tac
from clinicai.services.khach_tra_thuoc.hoan_tac import hoan_tac_phieu_hoan
from clinicai.services.pharmacy_service import PharmacyService
from tests.services.khach_tra_moi import tra_thuoc
from tests.services.test_tien_thuoc_cp1_db import Quay, q  # noqa: F401
from tests.services.test_tien_thuoc_cp3_db import (
    _giao,
    _huy_phieu,
    _san_sang,
    _thu,
    _ton,
)

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

TON_DAU = 20
CHOT = "trg_phieu_kho_go_tra_hop_le"


@pytest.fixture(params=["0", "1"], ids=["khong-gan-lo", "bat-buoc-lo"], autouse=True)
def _che_do(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "0")
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", request.param)


async def _da_giao(q: Quay, so: int = 5) -> dict[str, str]:
    """Đơn `so` viên đã thu, đã giao từ một lô có 20 viên."""
    rx, _, lo = await _san_sang(q, so, TON_DAU)
    lan = str((await _thu(q))["payment_cycle_id"])
    await _giao(q, rx, lo, so)
    return {"rx": rx, "lo": lo, "lan": lan, "xuat": await _lan_giao(q, rx)}


async def _lan_giao(q: Quay, rx: str) -> str:
    """Lần giao mới nhất của dòng đơn."""
    return str(
        await q.pool.fetchval(
            "SELECT id FROM inventory_txn WHERE txn_type = 'DISPENSE'"
            " AND ref_id = $1::uuid ORDER BY performed_at DESC LIMIT 1",
            rx,
        )
    )


async def _tra(q: Quay, g: dict[str, str], so: int) -> str:
    return str((await tra_thuoc(q.pool, q.duoc_si, g["xuat"], so))["id"])


async def _go_tra(q: Quay, phieu: str) -> dict[str, Any]:
    return await hoan_tac_phieu_hoan(
        q.pool,
        identity=q.duoc_si,
        khoa_gui=uuid.uuid4().hex,
        phieu_id=phieu,
        ly_do="Ghi nhầm khách",
    )


async def _go_giao(q: Quay, g: dict[str, str]) -> None:
    await PharmacyService(q.pool).hoan_tac_giao(
        identity=q.duoc_si, dispense_txn_id=g["xuat"], ly_do="Giao nhầm khách"
    )


# ── Khách trả ghi nhầm, đã hoàn tác: huỷ phiếu và Hoàn tác giao vẫn phải chạy ──


async def test_huy_phieu_sau_khi_hoan_tac_lan_tra(q: Quay) -> None:
    g = await _da_giao(q)
    await _go_tra(q, await _tra(q, g, 2))
    await _huy_phieu(q, g["lan"])
    assert await _ton(q, g["lo"]) == TON_DAU


async def test_huy_phieu_khi_con_mot_lan_tra_that(q: Quay) -> None:
    """Trả nhầm 2 (đã hoàn tác) rồi trả thật 1: huỷ phiếu đưa nốt 4 viên về."""
    g = await _da_giao(q)
    await _go_tra(q, await _tra(q, g, 2))
    await _tra(q, g, 1)
    await _huy_phieu(q, g["lan"])
    assert await _ton(q, g["lo"]) == TON_DAU


async def test_hoan_tac_giao_sau_khi_hoan_tac_lan_tra(q: Quay) -> None:
    g = await _da_giao(q)
    await _go_tra(q, await _tra(q, g, 2))
    await _go_giao(q, g)
    assert await _ton(q, g["lo"]) == TON_DAU


async def test_huy_phieu_khi_lan_tra_bi_go_sau_hoan_tac_giao(
    q: Quay, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dữ liệu cũ: trả 2 → Hoàn tác giao → gỡ phiếu trả (trước 24/12 còn bấm được). Số
    trong máy đã hụt 2, nhưng huỷ phiếu thu vẫn phải chạy — người dùng không bị kẹt."""
    g = await _da_giao(q)
    phieu = await _tra(q, g, 2)
    await _go_giao(q, g)
    monkeypatch.setattr(hoan_tac, "_chan_lan_giao_da_dong", AsyncMock())
    await q.pool.execute(f"ALTER TABLE phieu_kho DISABLE TRIGGER {CHOT}")
    try:
        await _go_tra(q, phieu)
    finally:
        await q.pool.execute(f"ALTER TABLE phieu_kho ENABLE TRIGGER {CHOT}")
    await _huy_phieu(q, g["lan"])
    assert await q.pool.fetchval(
        "SELECT status = 'VOIDED' FROM payment_cycle WHERE payment_cycle_id = $1::uuid",
        g["lan"],
    )


# ── Lần giao đã đóng: không gỡ phiếu trả nữa, tồn không hụt, và còn đường đi tiếp ──


async def _thu_giao_lai(q: Quay, g: dict[str, str]) -> None:
    """Lối thoát mà câu từ chối chỉ ra: thu lại rồi giao đủ 5 viên."""
    await _thu(q)
    lo = g["lo"]
    if os.environ["CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY"] == "1":
        assert await q.pool.fetchval(
            "SELECT count(*) FROM prescription_allocation"
            " WHERE prescription_id = $1::uuid AND released_at IS NULL",
            g["rx"],
        )
    await _giao(q, g["rx"], lo, 5)
    assert await _ton(q, lo) == TON_DAU - 5


@pytest.mark.parametrize("tra", [2, 5])
async def test_huy_phieu_roi_go_phieu_tra(q: Quay, tra: int) -> None:
    """Trả hết 5 viên thì sổ không có dòng đảo nào: vẫn phải nhận ra lần thu đã huỷ."""
    g = await _da_giao(q)
    phieu = await _tra(q, g, tra)
    await _huy_phieu(q, g["lan"])
    assert await _ton(q, g["lo"]) == TON_DAU
    with pytest.raises(ConflictError, match="Không cần hoàn tác phiếu .* thu lại rồi"):
        await _go_tra(q, phieu)
    assert await _ton(q, g["lo"]) == TON_DAU
    await _thu_giao_lai(q, g)
    # Thu và giao lại rồi, phiếu trả của lần giao CŨ vẫn không gỡ được.
    with pytest.raises(ConflictError, match="Không cần hoàn tác"):
        await _go_tra(q, phieu)
    assert await _ton(q, g["lo"]) == TON_DAU - 5


async def test_hoan_tac_giao_roi_go_phieu_tra(q: Quay) -> None:
    g = await _da_giao(q)
    phieu = await _tra(q, g, 2)
    await _go_giao(q, g)
    with pytest.raises(ConflictError, match="hoàn tác lần thu, thu lại rồi giao đủ"):
        await _go_tra(q, phieu)
    assert await _ton(q, g["lo"]) == TON_DAU
    await _huy_phieu(q, g["lan"])
    await _thu_giao_lai(q, g)


async def test_hoan_tac_giao_roi_giao_tiep_phan_chua_giao(q: Quay) -> None:
    """Lần thu đã qua ngày (không huỷ được): 3 viên chưa giao vẫn giao tiếp được."""
    g = await _da_giao(q)
    phieu = await _tra(q, g, 2)
    await _go_giao(q, g)
    with pytest.raises(ConflictError, match="giao tiếp phần chưa giao"):
        await _go_tra(q, phieu)
    await _giao(q, g["rx"], g["lo"], 3)
    assert await _ton(q, g["lo"]) == TON_DAU - 3


async def test_go_phieu_tra_khi_lan_giao_con_mo_van_duoc(q: Quay) -> None:
    """Chỉ chặn lần giao đã đóng: lần thu TRƯỚC đã huỷ không khoá lần giao mới."""
    g = await _da_giao(q)
    await _huy_phieu(q, g["lan"])
    await _thu_giao_lai(q, g)
    g["xuat"] = await _lan_giao(q, g["rx"])
    await _go_tra(q, await _tra(q, g, 2))
    assert await _ton(q, g["lo"]) == TON_DAU - 5


async def _cho_xep_hang(q: Quay, so: int) -> None:
    """Đợi tới khi đúng `so` lệnh đang đứng chờ khoá trong DB này."""
    for _ in range(500):
        if so == await q.pool.fetchval(
            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
            " AND wait_event_type = 'Lock'"
        ):
            return
        await asyncio.sleep(0.01)
    raise AssertionError(f"không thấy {so} lệnh xếp hàng")


@pytest.mark.parametrize("tra", [2, 5])
@pytest.mark.parametrize("dong", ["huy-phieu", "hoan-tac-giao"])
@pytest.mark.parametrize("truoc", ["go-truoc", "go-sau"])
async def test_bam_cung_luc_khong_hut_ton(
    q: Quay, truoc: str, dong: str, tra: int
) -> None:
    """Người A gỡ phiếu trả, người B huỷ phiếu / Hoàn tác giao, cùng đứng chờ một
    lượt khám. Ai vào trước cũng được: B xong thì mọi viên ở lô; B bị từ chối thì
    đúng số khách còn cầm."""
    g = await _da_giao(q)
    phieu = await _tra(q, g, tra)

    async def b() -> None:
        await (_huy_phieu(q, g["lan"]) if dong == "huy-phieu" else _go_giao(q, g))

    viec: dict[str, asyncio.Task[Any]] = {}
    async with q.pool.acquire() as giu, giu.transaction():
        await giu.execute(
            "SELECT 1 FROM visit WHERE visit_id = $1 FOR UPDATE", q.visit_id
        )
        for i, ai in enumerate("AB" if truoc == "go-truoc" else "BA", start=1):
            viec[ai] = asyncio.create_task(_go_tra(q, phieu) if ai == "A" else b())
            await _cho_xep_hang(q, i)
    kq = await asyncio.gather(viec["A"], viec["B"], return_exceptions=True)
    la = [k for k in kq if isinstance(k, Exception) and type(k) is not ConflictError]
    assert not la, la
    go_duoc, b_duoc = (not isinstance(k, Exception) for k in kq)
    if truoc == "go-truoc":
        assert go_duoc and b_duoc
    else:  # đúng một người bị từ chối
        assert go_duoc != b_duoc
    assert await _ton(q, g["lo"]) == TON_DAU - (0 if b_duoc else 5)


@pytest.mark.parametrize("dong", ["huy-phieu", "hoan-tac-giao"])
async def test_postgres_tu_choi_khi_dich_vu_quen_hoi(
    q: Quay, monkeypatch: pytest.MonkeyPatch, dong: str
) -> None:
    """Bỏ bước hỏi ở Python: trigger vẫn chặn, không dòng nào lọt vào sổ."""
    g = await _da_giao(q)
    phieu = await _tra(q, g, 2)
    await (_huy_phieu(q, g["lan"]) if dong == "huy-phieu" else _go_giao(q, g))
    monkeypatch.setattr(hoan_tac, "_chan_lan_giao_da_dong", AsyncMock())
    with pytest.raises(asyncpg.CheckViolationError, match="không gỡ phiếu khách trả"):
        await _go_tra(q, phieu)
    assert await _ton(q, g["lo"]) == TON_DAU
