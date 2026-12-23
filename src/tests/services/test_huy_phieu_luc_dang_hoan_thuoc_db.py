"""Huỷ phiếu thuốc lúc người khác đang hoàn trên cùng phiếu (24/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_huy_phieu_luc_dang_hoan_thuoc_db.py

Lỗi do bộ bấm ngẫu nhiên ``test_tien_mo_phong_thuoc_db`` tìm ra (hai người).
"""

# ruff: noqa: F811 — fixture q / co được import từ CP1 / G7.

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from clinicai.services.payment_service import PaymentService
from tests.services.test_hoan_thuoc_lap_db import _giao_tay, _lan  # noqa: F401
from tests.services.test_khach_tra_thuoc_db import _da_giao
from tests.services.test_kho_quay_db import Co, co  # noqa: F401
from tests.services.test_tien_thuoc_cp1_db import q  # noqa: F401
from tests.services.test_tien_thuoc_cp3_db import _huy_phieu
from tests.services.test_tien_thuoc_cp5_db import _hoan

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def test_huy_phieu_bat_dau_truoc_lan_hoan_nhung_xong_sau(
    co: Co, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Người A bấm huỷ phiếu; chưa kịp khoá lượt thì người B hoàn xong 3 viên. Lệnh
    huỷ chỉ còn trả phần còn lại — giờ huỷ không được đứng trước giờ hoàn."""
    pool = co.q.pool
    g = await _da_giao(co, 5)
    lan = await _lan(co, g)
    da_vao, cho_di = asyncio.Event(), asyncio.Event()
    goc = PaymentService._khoa_lan_thu

    async def cham(*a: Any, **kw: Any) -> Any:
        da_vao.set()
        await cho_di.wait()
        return await goc(*a, **kw)

    monkeypatch.setattr(PaymentService, "_khoa_lan_thu", staticmethod(cham))
    huy = asyncio.create_task(_huy_phieu(co.q, lan))
    await da_vao.wait()
    await _hoan(co.q, lan, 3)
    cho_di.set()
    await huy
    r = await pool.fetchrow(
        "SELECT c.closed_at >= r.completed_at AS dung FROM payment_cycle c"
        " JOIN payment_refund r USING (payment_cycle_id)"
        " WHERE c.payment_cycle_id = $1::uuid AND c.status = 'VOIDED'",
        lan,
    )
    assert r is not None and r["dung"]
