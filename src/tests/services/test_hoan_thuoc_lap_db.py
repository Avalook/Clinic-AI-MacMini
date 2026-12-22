"""Quầy không trả tiền hai lần cho cùng số thuốc khách đã trả (lỗi F01, 22/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_hoan_thuoc_lap_db.py

Kho nhận thuốc khách trả chỉ GHI tiền phải trả (`tien_hoan_thuoc`); tiền mặt ra ở
quầy. Trước bản sửa, khách trả 2 viên mà quầy bấm hoàn 2 viên hai lần thì lần sau vẫn
qua, vì trần hoàn chỉ nhìn số đã thu.
"""

# ruff: noqa: F811 — fixture q / co được import từ CP1 / G7.

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.services.hoan_tien_service import HoanTienService, hoan_cua_cac_lan_thu
from tests.services.test_khach_tra_thuoc_db import _da_giao, _hoan_tac, _tra
from tests.services.test_kho_quay_db import Co, co  # noqa: F401
from tests.services.test_tien_thuoc_cp1_db import q  # noqa: F401
from tests.services.test_tien_thuoc_cp5_db import _hoan

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _giao_tay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "0")
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0")


async def _lan(co: Co, g: dict[str, Any]) -> str:
    return str(
        await co.q.pool.fetchval(
            "SELECT payment_cycle_id::text FROM payment_bill_line WHERE source_id = $1",
            g["rx"],
        )
    )


async def _da_chi(co: Co, lan: str) -> int:
    return int(
        await co.q.pool.fetchval(
            "SELECT coalesce(sum(amount), 0) FROM payment_refund"
            " WHERE payment_cycle_id = $1::uuid AND status IN ('PENDING','COMPLETED')",
            lan,
        )
    )


async def test_kho_nhan_truoc_quay_hoan_lan_hai_bi_chan(co: Co) -> None:
    g = await _da_giao(co, 5)
    lan = await _lan(co, g)
    await _tra(co, g, 2)
    await _hoan(co.q, lan, 2)
    with pytest.raises(ConflictError, match="mới trả 2"):
        await _hoan(co.q, lan, 2)
    assert await _da_chi(co, lan) == 2 * g["gia"]


async def test_quay_hoan_truoc_kho_nhan_sau_khong_hoan_them(co: Co) -> None:
    g = await _da_giao(co, 5)
    lan = await _lan(co, g)
    await _hoan(co.q, lan, 2)
    await _tra(co, g, 2)
    with pytest.raises(ConflictError, match="mới trả 2"):
        await _hoan(co.q, lan, 2)
    assert await _da_chi(co, lan) == 2 * g["gia"]


async def test_khach_tra_them_thi_hoan_them_duoc_toi_het_dong(co: Co) -> None:
    g = await _da_giao(co, 5)
    lan = await _lan(co, g)
    await _tra(co, g, 2)
    await _hoan(co.q, lan, 2)
    await _tra(co, g, 3)
    await _hoan(co.q, lan, 3)
    assert await _da_chi(co, lan) == 5 * g["gia"]


async def test_phieu_tra_da_hoan_tac_thi_khong_con_tinh(co: Co) -> None:
    """Phiếu kho ghi nhầm đã hoàn tác: dòng về như chưa có phiếu trả nào."""
    g = await _da_giao(co, 5)
    lan = await _lan(co, g)
    phieu = await _tra(co, g, 2)
    await _hoan_tac(co, phieu["id"])
    await _hoan(co.q, lan, 1)
    assert await _da_chi(co, lan) == g["gia"]


async def test_hai_quay_cung_hoan_mot_lan_tra(co: Co) -> None:
    g = await _da_giao(co, 5)
    lan = await _lan(co, g)
    await _tra(co, g, 2)
    kq = await asyncio.gather(
        *(_hoan(co.q, lan, 2) for _ in range(3)), return_exceptions=True
    )
    assert sum(isinstance(k, dict) for k in kq) == 1
    assert all(isinstance(k, dict | ConflictError) for k in kq)
    assert await _da_chi(co, lan) == 2 * g["gia"]


async def test_hoan_cho_chuyen_khoan_cung_tinh_va_dong_thi_mo_lai(co: Co) -> None:
    g = await _da_giao(co, 5)
    lan = await _lan(co, g)
    await _tra(co, g, 2)
    cho = await _hoan(co.q, lan, 2, method="TRANSFER")
    with pytest.raises(ConflictError, match="mới trả 2"):
        await _hoan(co.q, lan, 1)
    await HoanTienService(co.q.pool).dong(
        identity=co.q.thu_ngan,
        refund_id=cho["refund_id"],
        trang_thai="CANCELLED",
        reason="Khách đổi sang tiền mặt",
    )
    await _hoan(co.q, lan, 2)
    assert await _da_chi(co, lan) == 2 * g["gia"]


async def test_man_hien_dung_so_con_hoan_duoc(co: Co) -> None:
    g = await _da_giao(co, 5)
    lan = await _lan(co, g)

    async def con() -> list[int]:
        async with co.q.pool.acquire() as conn:
            kq = await hoan_cua_cac_lan_thu(conn, co.q.thu_ngan, [lan])
        return [int(d["con_hoan"]) for d in kq[lan]["dong_hoan_duoc"]]

    await _tra(co, g, 2)
    assert await con() == [5]  # lần hoàn đầu: như cũ (KB8 hoàn cả phiếu)
    await _hoan(co.q, lan, 2)
    assert await con() == [0]
    await _tra(co, g, 1)
    assert await con() == [1]
