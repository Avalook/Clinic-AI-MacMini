"""Cửa nào đi luật KHO, cửa nào đi luật QUẦY (Tuyền 08/12/2026).

Khoá danh sách: thêm / bỏ một cửa ghi của kho thuốc mà không đi qua đúng cổng thì đỏ.
Bán / giao ở `/pharmacy` KHÔNG đổi — vẫn `pharmacy.dispense`.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from clinicai.main import app
from clinicai.permissions import cua_kho_quay as c

P = "/api/v1/pharmacy"
T = "/api/v1/thuoc"

THU_KHO = {
    ("POST", f"{P}/doi-ten-goc"),
    ("POST", f"{P}/hoan-tac-doi-ten-goc"),
    ("POST", f"{P}/gan-ma-vach"),
    ("POST", f"{P}/go-ma-vach"),
    ("POST", f"{P}/danh-muc"),
    ("POST", f"{P}/phieu-nhap"),
    ("POST", f"{P}/kiem-kho"),
    ("POST", f"{P}/hoan-tac-kiem-kho"),
    ("POST", f"{P}/receive"),
    ("POST", f"{P}/sua-so-kiem-ke"),  # sửa số sau cùng ở Báo cáo kho
    ("PUT", f"{T}/{{thuoc_id}}/cach-dung"),
    ("PUT", f"{T}/{{thuoc_id}}/don-vi-con"),
    ("GET", f"{T}/{{thuoc_id}}/xoa-duoc"),
    ("POST", f"{T}/{{thuoc_id}}/xoa"),
    ("POST", f"{T}/da-xoa/{{ban_luu_id}}/khoi-phuc"),
}
QUAY = {
    ("POST", f"{P}/khach-tra-thuoc/xem-truoc"),
    ("POST", f"{P}/khach-tra-thuoc/ghi"),
    ("POST", f"{P}/khach-tra-thuoc/hoan-tac"),
    ("POST", f"{P}/chuyen-kho"),
    ("POST", f"{P}/hoan-tac-chuyen-kho"),
    ("POST", f"{P}/kiem-ke-ca"),
}
THEO_LO = {
    ("POST", f"{P}/sua-lo"),
    ("POST", f"{P}/huy-lo-het-han"),
    ("POST", f"{P}/hoan-huy-lo"),
    ("POST", f"{P}/adjust"),
    ("POST", f"{P}/discard"),
    ("POST", f"{P}/gan-lo"),  # tab đã ẩn, cửa còn trừ kho
}
THEO_LAN = {
    ("POST", f"{P}/kiem-ke-ca/{{phieu_id}}/{viec}")
    for viec in (
        "dem",
        "chep-lan-gan-nhat",
        "chot",
        "sua-so-dem",
        "dieu-chinh",
        "hoan-tac-dieu-chinh",
    )
}


def _cua(cong: Callable[..., Any]) -> set[tuple[str, str]]:
    ra: set[tuple[str, str]] = set()
    for route in app.routes:
        dep = getattr(route, "dependant", None)
        if dep and any(d.call is cong for d in dep.dependencies):
            ra |= {(m, route.path) for m in route.methods}  # type: ignore[attr-defined]
    return ra


def test_cua_kho_chi_thu_kho() -> None:
    assert _cua(c.cua_thu_kho) == THU_KHO


def test_cua_quay_thu_kho_hoac_dang_truc() -> None:
    assert _cua(c.cua_quay) == QUAY


def test_sua_lo_theo_noi_chua_cua_lo() -> None:
    assert _cua(c.cua_lo) == THEO_LO


def test_lan_kiem_ke_theo_ca_cua_lan() -> None:
    assert _cua(c.cua_lan_kiem_ke) == THEO_LAN


def _quyen(path: str, method: str) -> set[str]:
    for route in app.routes:
        if getattr(route, "path", "") == path and method in getattr(
            route, "methods", set()
        ):
            return {
                q
                for d in route.dependant.dependencies  # type: ignore[attr-defined]
                for q in getattr(d.call, "quyen", ())
            }
    raise AssertionError(f"không thấy đường {method} {path}")


def test_ban_giao_o_pharmacy_khong_doi() -> None:
    assert _quyen(f"{P}/dispense", "POST") == {"pharmacy.dispense"}
    assert _quyen(f"{P}/refuse", "POST") == {"pharmacy.dispense"}
