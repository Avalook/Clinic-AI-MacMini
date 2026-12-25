"""Quầy dịch vụ chỉ gửi lượt màn có hiện — không được bỏ nhầm khách đang chờ."""

from __future__ import annotations

from typing import Any

import pytest

from clinicai.services.quay_gon import bo_luot_khong_hien


def _luot(ma: str, **k: Any) -> dict[str, Any]:
    return {
        "visit_id": ma,
        "da_ve": True,
        "cho_thu": False,
        "tick_lai": False,
        "xep_phong": [],
        "services": [{"name": "Siêu âm"}],
        **k,
    }


def _bang(*luot: dict[str, Any]) -> dict[str, Any]:
    return {
        "items": list(luot),
        "paid": [{"visit_id": i["visit_id"], "kind": "dich_vu"} for i in luot],
        "dem": {"cho_thu": 0},
    }


def test_luot_cu_da_xong_khong_gui_nhung_van_dem() -> None:
    ra = bo_luot_khong_hien(_bang(_luot("a"), _luot("b"), _luot("c", services=[])))
    assert ra["items"] == [] and ra["paid"] == []
    # "c" không có khoản dịch vụ: màn vốn không đếm vào "đã thu xong".
    assert ra["dem"]["luot_an"] == 2


@pytest.mark.parametrize(
    "co",
    [
        {"cho_thu": True},  # còn khoản chờ thu / tiền thừa, dù đã về từ tháng trước
        {"tick_lai": True},  # khối "Khách đã bỏ dịch vụ"
        {"xep_phong": [{"order_id": "o"}]},  # khối "Đã thu — chờ vào phòng"
        {"da_ve": False},  # khách còn ở phòng khám
    ],
)
def test_luot_con_viec_o_quay_thi_giu(co: dict[str, Any]) -> None:
    ra = bo_luot_khong_hien(_bang(_luot("a", **co), _luot("b")))
    assert [i["visit_id"] for i in ra["items"]] == ["a"]
    assert [p["visit_id"] for p in ra["paid"]] == ["a"]
    assert ra["dem"]["luot_an"] == 1
