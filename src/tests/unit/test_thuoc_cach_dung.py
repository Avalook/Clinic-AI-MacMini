"""Cách dùng có cấu trúc (PR E, 26/11/2026) — câu in, liều/ngày, đọc bản chụp. Thuần.

Phần máy suy số ngày / ngày hết từ số lượng đã gỡ (Tuyền 03/12: "hiểu sai đề bài");
liều × số ngày → số lượng ở `test_don_thuoc_lieu_ngay.py`.
"""

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction

import pytest
from pydantic import ValidationError

from clinicai.services.thuoc.cach_dung import CachDung, cau_cach_dung, doc_ct, lieu_ngay

ECANIX = CachDung(kieu="ngay", moi_lan=Decimal(1), so_lan=2, thoi_diem="sau ăn sáng")


def test_tuan_2_lan_1_vien() -> None:
    ct = CachDung(kieu="tuan", moi_lan=Decimal(1), so_lan=2)
    assert lieu_ngay(ct) == Fraction(2, 7)
    assert cau_cach_dung(ct) == "Tuần 2 lần, mỗi lần 1 viên."


def test_cach_ngay() -> None:
    ct = CachDung(kieu="cach_ngay", moi_lan=Decimal(1))
    assert lieu_ngay(ct) == Fraction(1, 2)
    assert cau_cach_dung(ct) == "Cách ngày 1 lần, mỗi lần 1 viên."


def test_chu_ky_cau() -> None:
    ct = CachDung(kieu="chu_ky", moi_lan=Decimal(1), so_lan=1, tu_ngay=5, den_ngay=25)
    assert "từ ngày 5 đến ngày 25 chu kỳ kinh" in cau_cach_dung(ct)


def test_khoang_chua_chon_khong_ra_lieu() -> None:
    ct = CachDung(kieu="ngay", khoang_lan=(Decimal(1), Decimal(2)), so_lan=2)
    assert lieu_ngay(ct) is None
    assert cau_cach_dung(ct) == "Ngày 2 lần, mỗi lần 1–2 viên."
    chon = ct.model_copy(update={"moi_lan": Decimal(2)})
    assert lieu_ngay(chon) == 4


def test_khoang_chon_ngoai_khoang_bi_tu_choi() -> None:
    with pytest.raises(ValidationError):
        CachDung.model_validate(
            {"kieu": "ngay", "moi_lan": 3, "khoang_lan": [1, 2], "so_lan": 1}
        )


def test_lieu_nua_vien() -> None:
    ct = CachDung(kieu="ngay", moi_lan=Decimal("0.5"), so_lan=1)
    assert lieu_ngay(ct) == Fraction(1, 2)
    assert cau_cach_dung(ct) == "Ngày 1 lần, mỗi lần 0,5 viên."


def test_chi_chu_giu_chu() -> None:
    ct = CachDung(kieu="chu")
    assert lieu_ngay(ct) is None
    assert cau_cach_dung(ct, " Bôi lớp mỏng ") == "Bôi lớp mỏng"
    assert cau_cach_dung(None, "chữ cũ") == "chữ cũ"


def test_cau_co_trong_ngay_va_thoi_diem() -> None:
    ct = ECANIX.model_copy(update={"trong_ngay": 30})
    cau = "Ngày 2 lần, mỗi lần 1 viên, trong 30 ngày. Sau ăn sáng."
    assert cau_cach_dung(ct) == cau


@pytest.mark.parametrize(
    ("ten", "lieu", "so"),
    [
        ("hộp 60 viên", "viên", Fraction(60)),
        ("Hộp  30 Viên", "viên", Fraction(30)),
        ("hộp 25 que", "viên", None),  # con trong tên khác đơn vị liều → không đoán
        ("hộp", "viên", None),  # không ghi số → kho phải khai
        ("hộp 0 viên", "viên", None),
    ],
)
def test_doc_so_con_trong_ten_don_vi(ten: str, lieu: str, so: Fraction | None) -> None:
    from clinicai.services.thuoc.cach_dung_db import (
        lieu_moi_don_vi_kho,
        so_con_trong_ten,
    )

    assert so_con_trong_ten(ten, lieu) == so
    ct = CachDung.model_validate({"kieu": "ngay", "moi_lan": 1, "so_lan": 2})
    # Kho đã khai số thì số khai thắng chữ trong tên.
    assert lieu_moi_don_vi_kho(ct, ten, Decimal(50)) == Fraction(50)
    assert lieu_moi_don_vi_kho(ct, ten, None) == so


def test_doc_ct_hong_tra_none() -> None:
    assert doc_ct('{"kieu": "la"}') is None
    assert doc_ct("không phải json") is None
    assert doc_ct({"kieu": "ngay", "moi_lan": 1, "so_lan": 2}) is not None
