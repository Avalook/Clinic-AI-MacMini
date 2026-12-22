"""Đơn thuốc theo liều 1 ngày × số ngày (Tuyền 03/12, kế hoạch LIEU-NGAY việc 2).

Ca biên viết trước khi code: rác (chữ, âm, 0, quá lớn, số lẻ quá 3 chữ) đọc ra None
và đường lưu trả 422 câu tiếng Việt; trống → số lượng gõ tay đi nguyên; làm tròn LÊN;
đơn vị nhỏ nhất bán được (viên khi quầy bán viên, hộp khi quầy chỉ bán hộp).
"""

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction
from typing import Any

import pytest

from clinicai.api.exceptions import ValidationError
from clinicai.services.don_vi_thuoc import BangDonVi, DonViBan
from clinicai.services.thuoc.cach_dung import (
    doc_lieu_ngay,
    doc_so_ngay_dung,
    so_luong_theo_lieu,
)
from clinicai.services.thuoc.cach_dung_db import (
    DonViLieu,
    chuan_hoa_dong,
    don_vi_lieu,
    lieu_ra,
)

VIEN = DonViLieu("viên", "viên", Fraction(1))


@pytest.mark.parametrize(
    ("chu", "so"),
    [
        ("2", Decimal(2)),
        ("0,5", Decimal("0.5")),
        (" 1.5 ", Decimal("1.5")),
        (3, Decimal(3)),
        (0.25, Decimal("0.25")),
        ("100", Decimal(100)),
        ("0.125", Decimal("0.125")),
    ],
)
def test_doc_lieu_hop_le(chu: Any, so: Decimal) -> None:
    assert doc_lieu_ngay(chu) == so


@pytest.mark.parametrize(
    "rac",
    [None, "", "  ", "abc", "-1", "0", "0,0", "100.001", "101", "1e3", "nan", "inf",
     "1/2", "2 viên", "0.0001", True, "١٢"],
)  # fmt: skip
def test_doc_lieu_rac_tra_none_khong_nem(rac: Any) -> None:
    assert doc_lieu_ngay(rac) is None


@pytest.mark.parametrize("rac", [None, "", "abc", "0", "-3", "366", "2.5", "10 ngày",
                                 True, 1e9])  # fmt: skip
def test_doc_so_ngay_rac_tra_none(rac: Any) -> None:
    assert doc_so_ngay_dung(rac) is None


def test_doc_so_ngay_hop_le() -> None:
    assert doc_so_ngay_dung("10") == 10 and doc_so_ngay_dung(365) == 365


@pytest.mark.parametrize(
    ("lieu", "ngay", "moi", "sl"),
    [
        ("2", 10, 1, 20),  # kịch bản Tuyền: 2 × 10 = 20 viên
        ("0.5", 7, 1, 4),  # 3,5 viên → 4 (làm tròn LÊN)
        ("1.5", 3, 1, 5),  # 4,5 → 5
        ("2", 10, 15, 2),  # quầy chỉ bán hộp 15 viên: 20 viên → 2 hộp
        ("2", 15, 30, 1),  # 30 viên vừa đủ 1 hộp 30
        ("100", 365, 1, 36500),
    ],
)
def test_so_luong_lam_tron_len(lieu: str, ngay: int, moi: int, sl: int) -> None:
    assert so_luong_theo_lieu(Decimal(lieu), ngay, Fraction(moi)) == sl


def _bang(goc: str, *dong: tuple[str, str, bool]) -> BangDonVi:
    return BangDonVi(
        goc=goc,
        gia_goc=Decimal(1000),
        dong={
            d: DonViBan(don_vi=d, he_so=Decimal(h), gia=Decimal(9), dang_ban=b)
            for d, h, b in dong
        },
        me=dong[0][0] if dong else "",
    )


def test_don_vi_lieu_goc_vien_me_hop() -> None:
    """Ecanix: gốc viên, hộp = 60 (đơn vị kê mặc định) → liều + số lượng theo viên."""
    assert don_vi_lieu(_bang("viên", ("hộp", "60", True)), None, None) == VIEN


def test_don_vi_lieu_con_khai_o_danh_muc_quay_chi_ban_hop() -> None:
    """Kofio: gốc hộp, Danh mục khai con "viên" 15 mà quầy không bán viên → liều theo
    viên, số lượng ra hộp (không ghi "20 viên" quầy không bán được)."""
    d = don_vi_lieu(_bang("hộp"), "viên", Decimal(15))
    assert d == DonViLieu("viên", "hộp", Fraction(15))


def test_don_vi_lieu_con_dang_ban_thi_ban_theo_con() -> None:
    """Quầy bán được gói (1 gói = 0,1 hộp): đơn vị nhỏ nhất bán được là gói."""
    d = don_vi_lieu(_bang("hộp", ("gói", "0.1", True)), "gói", Decimal(10))
    assert d == DonViLieu("gói", "gói", Fraction(1))


def test_don_vi_lieu_bo_qua_don_vi_khong_ban() -> None:
    """Vỉ đã tắt bán → không lấy làm đơn vị số lượng."""
    d = don_vi_lieu(_bang("hộp", ("vỉ", "0.1", False)), None, None)
    assert d.ban == "hộp"


def _dong(**them: Any) -> dict[str, Any]:
    return {"drug_catalog_id": "t", "drug_name": "Thử", "quantity": "3 tuýp", **them}


def test_trong_lieu_so_luong_go_tay_di_nguyen() -> None:
    for them in ({}, {"lieu_ngay": "", "so_ngay": ""}, {"lieu_ngay": None}):
        ra = chuan_hoa_dong(_dong(**them), VIEN)
        assert ra["quantity"] == "3 tuýp"
        assert ra["lieu_ngay"] is None and ra["so_ngay"] is None


def test_chi_co_lieu_chua_co_so_ngay_khong_tinh() -> None:
    ra = chuan_hoa_dong(_dong(lieu_ngay="2"), VIEN)
    assert ra["quantity"] == "3 tuýp" and ra["lieu_ngay"] == 2


def test_du_lieu_va_ngay_may_tinh_so_luong() -> None:
    ra = chuan_hoa_dong(_dong(lieu_ngay="2", so_ngay="10", quantity="99 hộp"), VIEN)
    assert ra["quantity"] == "20 viên"
    assert (ra["lieu_ngay"], ra["so_ngay"]) == (Decimal(2), 10)


def test_khong_ro_don_vi_thi_khong_tinh() -> None:
    """Thuốc ngoài danh mục (không có `DonViLieu`) — giữ số gõ tay."""
    ra = chuan_hoa_dong(_dong(lieu_ngay="2", so_ngay="10"), None)
    assert ra["quantity"] == "3 tuýp"


@pytest.mark.parametrize(
    ("them", "cau"),
    [
        ({"lieu_ngay": "abc"}, "Liều dùng"),
        ({"lieu_ngay": "-2"}, "Liều dùng"),
        ({"lieu_ngay": "0"}, "Liều dùng"),
        ({"lieu_ngay": 0}, "Liều dùng"),
        ({"lieu_ngay": "1000"}, "Liều dùng"),
        ({"so_ngay": "0"}, "Số ngày"),
        ({"so_ngay": "abc"}, "Số ngày"),
        ({"so_ngay": "400"}, "Số ngày"),
        ({"so_ngay": 2.5}, "Số ngày"),
    ],
)
def test_o_rac_tra_422_tieng_viet(them: dict[str, Any], cau: str) -> None:
    with pytest.raises(ValidationError) as loi:
        chuan_hoa_dong(_dong(**them), VIEN)
    assert cau in loi.value.message and "“Thử”" in loi.value.message


def test_lieu_ra_cho_man() -> None:
    assert lieu_ra({"lieu_ngay": Decimal("2.000"), "so_ngay": 10}) == {
        "lieu_ngay": "2",
        "so_ngay": 10,
    }
    assert lieu_ra({"lieu_ngay": Decimal("0.500"), "so_ngay": None})["lieu_ngay"] == (
        "0.5"
    )
    assert lieu_ra({"lieu_ngay": None, "so_ngay": None})["lieu_ngay"] is None
