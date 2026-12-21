"""Báo cáo cuối ngày cắt theo quyền — một luật cho JSON, CSV, Excel (1c).

Lỗi đã thấy (kế hoạch tài chính mục 3.3): cờ ``tai_chinh_day_du`` chỉ ép ở Excel,
JSON vẫn trả khối dòng tiền đầy đủ cho người không được xem.
"""

from __future__ import annotations

from typing import Any

import pytest

from clinicai.services.report_access_service import gioi_han_theo_quyen

BC: dict[str, Any] = {
    "tu": "2026-12-01",
    "den": "2026-12-01",
    "tong": {"thuc_thu": 1},
    "hang_hoa": [],
    "tai_chinh": {"dong_tien": {}},
    "khach_con_no": {"tong": 5},
}


def _quyen(**kw: bool) -> dict[str, Any]:
    return {"tai_chinh": True, "legacy": True, "tai_chinh_day_du": True, **kw}


@pytest.mark.parametrize(
    ("quyen", "co_tai_chinh", "co_no", "co_tong"),
    [
        (_quyen(), True, True, True),
        (_quyen(tai_chinh_day_du=False), False, True, True),
        (_quyen(legacy=False), True, False, True),
        (_quyen(legacy=False, tai_chinh_day_du=False), False, False, True),
        (_quyen(tai_chinh=False), False, False, False),
    ],
)
def test_cat_theo_quyen(
    quyen: dict[str, Any], co_tai_chinh: bool, co_no: bool, co_tong: bool
) -> None:
    kq = gioi_han_theo_quyen(dict(BC), quyen)
    assert ("tai_chinh" in kq, "khach_con_no" in kq, "tong" in kq) == (
        co_tai_chinh,
        co_no,
        co_tong,
    )
    assert kq["tu"] == "2026-12-01"


def test_thieu_co_day_du_coi_nhu_khong_duoc_xem() -> None:
    assert "tai_chinh" not in gioi_han_theo_quyen(
        dict(BC), {"tai_chinh": True, "legacy": True}
    )
