"""Bỏ dòng sinh từ lần đính chính trước: phải GỠ (giữ lịch sử), không xoá.

Trigger `prescription_dinh_chinh_guard` cấm DELETE dòng có
`created_in_correction_id` — trước #706 `lap_ke_hoach` xếp dòng đó vào nhóm
xoá nên bác sĩ bỏ nó thì 500.
"""

from __future__ import annotations

import pytest

from clinicai.services.dinh_chinh_don import CanLyDoDinhChinhError
from tests.lo_thu import thuoc_ke_co_hang
from tests.services.test_tien_thuoc_cp1_db import Quay, q  # noqa: F401
from tests.services.test_tien_thuoc_cp2_db import _luu_don
from tests.services.test_tien_thuoc_cp3_db import _san_sang
from tests.services.test_tien_thuoc_cp6_dinh_chinh_service_db import (
    LY_DO,
    _dong,
    _hien_hanh,
    _i,
)

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _bat_kho_thuoc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "1")


_co_hang = thuoc_ke_co_hang("Thuốc khác")


async def test_bo_dong_sinh_tu_dinh_chinh_truoc_la_go_khong_xoa(
    q: Quay,  # noqa: F811
) -> None:
    rx, _, _ = await _san_sang(q, 10, 100)
    await _luu_don(q, [_i(rx, "Thuốc khác", "10 viên", "S1")], ly_do=LY_DO)
    [moi] = await _hien_hanh(q)
    assert (await _dong(q, moi))["created_in_correction_id"] is not None
    with pytest.raises(CanLyDoDinhChinhError):
        await _luu_don(q, [])
    assert await _hien_hanh(q) == [moi]
    await _luu_don(q, [], ly_do=LY_DO)
    assert await _hien_hanh(q) == []
    m = await _dong(q, moi)
    assert m["removed_at"] is not None and m["removal_reason"] == LY_DO
