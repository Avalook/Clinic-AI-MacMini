"""Hàm thuần của khách trả thuốc + luật tiền chung (không DB)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from clinicai.services.khach_tra_thuoc.luat import doc_so_tra, ly_do_tra, so_gon
from clinicai.services.thuoc.tien_hoan import tien_hoan_theo_so_luong

D = Decimal


@pytest.mark.parametrize(
    ("vao", "ra"),
    [
        ("4", D(4)),
        ("2,5", D("2.5")),
        (" 3 ", D(3)),
        (7, D(7)),
        ("abc", None),
        ("", None),
        (None, None),
        ("0", None),
        ("-1", None),
        (True, None),
        ("NaN", None),
        ("inf", None),
        ("1e999", None),
    ],
)
def test_doc_so_tra_khong_nem(vao: Any, ra: Decimal | None) -> None:
    assert doc_so_tra(vao) == ra


def test_so_gon_kieu_viet() -> None:
    assert so_gon(D("10.000")) == "10" and so_gon(D("2.50")) == "2,5"


def test_ly_do_dung_khuon_tuyen_chot() -> None:
    kw: dict[str, Any] = {
        "khach": "A",
        "thuoc": "B",
        "so_luong": D(10),
        "don_vi": "viên",
        "lo": "C",
        "ngay": date(2026, 12, 3),
    }
    assert ly_do_tra(**kw, noi_ve="QUAY") == (
        "Khách A hoàn trả thuốc B 10 viên thuộc lô C, nhập lại lô C tại quầy ngày 3/12."
    )
    assert "tại kho" in ly_do_tra(**kw, noi_ve="KHO")
    # Cơ sở chưa tách kho / quầy: không nói nơi.
    assert ly_do_tra(**kw, noi_ve=None).endswith("nhập lại lô C ngày 3/12.")


def test_tien_khong_giam_gia_theo_don_gia() -> None:
    assert (
        tien_hoan_theo_so_luong(
            D(4),
            so_luong_tong=D(10),
            con_sl=D(10),
            con_tien=50_000,
            don_gia=D(5_000),
            line_total=50_000,
            giam=0,
        )
        == 20_000
    )


def test_tien_co_giam_gia_chia_ti_le_va_hai_lan_khong_vuot_dong() -> None:
    # Dòng 3 viên × 10.000 giảm 1.000 → đã thu 29.000.
    lan1 = tien_hoan_theo_so_luong(
        D(1),
        so_luong_tong=D(3),
        con_sl=D(3),
        con_tien=29_000,
        don_gia=D(10_000),
        line_total=29_000,
        giam=1_000,
    )
    assert lan1 == 9_667
    lan2 = tien_hoan_theo_so_luong(
        D(2),
        so_luong_tong=D(3),
        con_sl=D(2),
        con_tien=29_000 - lan1,
        don_gia=D(10_000),
        line_total=29_000,
        giam=1_000,
    )
    # Lấy nốt phần cuối thì lấy hết tiền còn lại — cộng lại đúng tiền dòng.
    assert lan1 + lan2 == 29_000
