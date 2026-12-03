"""Câu giải thích số lượng kê theo liều × số ngày (Tuyền 03/12/2026, Besuto gold mama).

Bàn khám ghi "1" + "hộp" mà không nói 60 viên → trông như máy tính sai. Máy chủ trả
sẵn câu "2 viên × 30 ngày = 60 viên → 1 hộp (1 hộp = 60 viên)"; số viên không tròn
hộp thì thêm "dư N viên" để bác sĩ thấy khách phải mua nguyên hộp. Ca biên viết trước.
"""

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction

import pytest

from clinicai.services.thuoc.cach_dung import cau_so_luong
from clinicai.services.thuoc.cach_dung_db import DonViLieu, cach_tinh_dong

HOP_60 = DonViLieu("viên", "hộp", Fraction(60))
VIEN = DonViLieu("viên", "viên", Fraction(1))
QC = "1 hộp = 60 viên"


@pytest.mark.parametrize(
    ("lieu", "ngay", "n", "cau"),
    [
        ("2", 30, 1, f"2 viên × 30 ngày = 60 viên → 1 hộp ({QC})"),
        ("1", 10, 1, f"1 viên × 10 ngày = 10 viên → 1 hộp ({QC}, dư 50 viên)"),
        ("2", 45, 2, f"2 viên × 45 ngày = 90 viên → 2 hộp ({QC}, dư 30 viên)"),
        ("0.5", 3, 1, f"0,5 viên × 3 ngày = 1,5 viên → 1 hộp ({QC}, dư 58,5 viên)"),
    ],
)
def test_hop_chua_vien(lieu: str, ngay: int, n: int, cau: str) -> None:
    assert cau_so_luong(Decimal(lieu), ngay, "viên", "hộp", Fraction(60)) == (n, cau)


def test_ban_dung_don_vi_lieu_khong_co_mui_ten() -> None:
    assert cau_so_luong(Decimal(1), 10, "viên", "viên", Fraction(1)) == (
        10,
        "1 viên × 10 ngày = 10 viên",
    )


@pytest.mark.parametrize(
    ("lieu", "ngay"), [(None, 30), (Decimal(2), None), (None, None)]
)
def test_thieu_lieu_hoac_ngay_khong_co_cau(
    lieu: Decimal | None, ngay: int | None
) -> None:
    assert cau_so_luong(lieu, ngay, "viên", "hộp", Fraction(60)) is None


def test_dong_khop_so_da_luu_thi_co_cau() -> None:
    d = {"lieu_ngay": "2", "so_ngay": 30, "quantity": "1 hộp"}
    assert cach_tinh_dong(d, HOP_60) == (
        "2 viên × 30 ngày = 60 viên → 1 hộp (1 hộp = 60 viên)"
    )


def test_so_da_luu_lech_phep_tinh_thi_khong_noi_sai() -> None:
    """Danh mục đổi số con sau khi kê, hoặc quầy đã sửa số: câu không khớp số đang
    hiện → không hiện câu (không giải thích một con số khác)."""
    d = {"lieu_ngay": "2", "so_ngay": 30, "quantity": "2 hộp"}
    assert cach_tinh_dong(d, HOP_60) is None


@pytest.mark.parametrize(
    "d",
    [
        {"lieu_ngay": None, "so_ngay": None, "quantity": "1 tuýp"},
        {"lieu_ngay": "abc", "so_ngay": 30, "quantity": "1 hộp"},
        {"lieu_ngay": "2", "so_ngay": "rác", "quantity": "1 hộp"},
    ],
)
def test_dong_rac_hoac_trong_tra_none_khong_nem(d: dict[str, object]) -> None:
    assert cach_tinh_dong(d, HOP_60) is None


def test_thuoc_ngoai_danh_muc_khong_co_cau() -> None:
    d = {"lieu_ngay": "1", "so_ngay": 10, "quantity": "10 viên"}
    assert cach_tinh_dong(d, None) is None
    assert cach_tinh_dong(d, VIEN) == "1 viên × 10 ngày = 10 viên"
