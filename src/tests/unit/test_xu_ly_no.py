"""Luật thuần của xử lý nợ (tài chính chặng 3b): xoá có hiệu lực tới số nợ đang có,
nhóm tuổi nợ, cờ cần nhắc, đọc số ngày nhắc từ đầu vào rác."""

from __future__ import annotations

from datetime import date

import pytest

from clinicai.services.tai_chinh.doc.nghia_vu import SoDu
from clinicai.services.tai_chinh.doc.no_va_vi import dong_no, dong_vi, nhom_tuoi
from clinicai.services.tai_chinh.ghi.xu_ly_no import doc_so_ngay_nhac_no
from clinicai.services.tai_chinh.nghia_vu import ap_xoa_no


@pytest.mark.parametrize(
    ("no", "xoa", "con_no", "da_xoa"),
    [
        (500, 500, 0, 500),  # xoá hết
        (500, 0, 500, 0),  # chưa xoá
        (300, 500, 0, 300),  # nợ nhỏ đi sau khi xoá: phần thừa không thành ví
        (0, 500, 0, 0),  # khách trả hết sau khi xoá: xoá hết hiệu lực
        (500, -5, 500, 0),  # rác âm không cộng nợ
    ],
)
def test_ap_xoa_no(no: int, xoa: int, con_no: int, da_xoa: int) -> None:
    sau = ap_xoa_no(SoDu(7, 8, 9, no), xoa)
    assert sau == SoDu(7, 8, 9, con_no, da_xoa)


@pytest.mark.parametrize(
    ("ngay", "nhom"),
    [
        (0, "0–7 ngày"),
        (7, "0–7 ngày"),
        (8, "8–30 ngày"),
        (30, "8–30 ngày"),
        (31, "31–60 ngày"),
        (60, "31–60 ngày"),
        (61, "Trên 60 ngày"),
    ],
)
def test_nhom_tuoi(ngay: int, nhom: str) -> None:
    assert nhom_tuoi(ngay) == nhom


def _r(phan: str, tuoi: int) -> dict[str, object]:
    return {
        "khach": "k",
        "full_name": "Khách thử",
        "patient_code": "BN1",
        "phone_primary": None,
        "visit_id": "v" if phan.startswith("luot:") else None,
        "ngay_kham": date(2026, 12, 1),
        "phan": phan,
        "so_tien": 500000,
        "tuoi_ngay": tuoi,
    }


def test_dong_no_can_nhac_va_co_the_xoa() -> None:
    d = dong_no(_r("luot:v", 30), so_ngay=30, co_the_xu_ly=True)
    assert d["can_nhac"] and d["co_the_xoa"] and d["ngay_kham"] == "2026-12-01"
    assert not dong_no(_r("luot:v", 29), 30, True)["can_nhac"]
    assert not dong_no(_r("luot:v", 99), 30, False)["co_the_xoa"], "kế toán chỉ xem"
    lt = dong_no(_r("lieu_trinh:x", 99), 30, True)
    assert lt["nguon"] == "Liệu trình" and not lt["co_the_xoa"]


def _v(phan: str, so: int, vi_khach: int) -> dict[str, object]:
    return {
        "khach": "k",
        "phan": phan,
        "visit_id": "v",
        "so_tien": so,
        "vi_khach": vi_khach,
        "full_name": "A",
        "patient_code": "BN1",
        "phone_primary": None,
        "ngay_kham": date(2026, 12, 1),
    }


def test_dong_vi_hoan_duoc_khi_ca_khoan_con_trong_vi() -> None:
    d = dong_vi(_v("luot:v", 1080, 1080), co_the_xu_ly=True)
    assert d["co_the_hoan"] and d["ly_do_khong"] is None and d["nguon"] == "Lượt khám"
    assert not dong_vi(_v("luot:v", 1080, 1080), False)["co_the_hoan"]
    da_dung = dong_vi(_v("luot:v", 1_080_000, 480_000), True)
    # 22/12: khách xin nốt phần còn lại thì hoàn được đúng phần ấy.
    assert da_dung["co_the_hoan"] and da_dung["hoan_toi_da"] == 480_000
    assert not dong_vi(_v("luot:v", 1080, 0), True)["co_the_hoan"]
    assert da_dung["ly_do_khong"] == (
        "Khách đã dùng một phần trả lượt khác — ví còn 480.000đ."
    )
    lt = dong_vi(_v("lieu_trinh:x", 500, 500), True)
    assert not lt["co_the_hoan"] and "màn liệu trình" in str(lt["ly_do_khong"])


@pytest.mark.parametrize(
    ("vao", "ra"),
    [
        (15, 15),
        ("15", 15),
        (" 7 ", 7),
        (1, 1),
        (365, 365),
        (0, None),
        (366, None),
        (-3, None),
        ("abc", None),
        ("", None),
        (None, None),
        (True, None),
        (1.5, None),
        ([3], None),
    ],
)
def test_doc_so_ngay_nhac_no_rac_ra_none(vao: object, ra: int | None) -> None:
    assert doc_so_ngay_nhac_no(vao) == ra
