"""Luật thuần nhỏ của khối tài chính (soát trước PR 22–23/12/2026): lệnh gửi lại phải
cùng số tiền, nợ toàn phòng khám không lộ cho người xem theo ca, ngày rác không 500,
link sang phòng mở đúng ngày và đúng dịch vụ."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest

from clinicai.core.clock import doc_ngay_xem
from clinicai.services.cashier_board_service import doc_khoang_ngay
from clinicai.services.report_access_service import (
    gioi_han_tai_chinh_ca,
    gioi_han_theo_quyen,
)
from clinicai.services.tai_chinh.doc.da_ve_con_cho import _dong_cho_man
from clinicai.services.tai_chinh.doc.tong_hop import khung_ky
from clinicai.services.tai_chinh.thu_mot_phan import gui_lai_dung_so
from clinicai.services.tien_thua_service import gom_theo_hinh_thuc


@pytest.mark.parametrize(
    ("amount", "con_no", "gui_vi", "thuc_thu", "la_gui_lai"),
    [
        (500, 0, 0, None, True),  # trả đúng hoá đơn, bấm lại
        (500, 0, 0, 500, True),
        (300, 200, 0, 300, True),  # trả thiếu 200, bấm lại đúng số ấy
        (300, 200, 0, None, False),  # lần trước trả thiếu, lần này trả đủ
        (600, 0, 100, None, False),  # lần trước trả dư vào ví
        (500, 0, 0, 300, False),  # đổi số tiền: không được coi là gửi lại
    ],
)
def test_gui_lai_phai_cung_so_tien(
    amount: int, con_no: int, gui_vi: int, thuc_thu: int | None, la_gui_lai: bool
) -> None:
    cho = {"amount": amount, "con_no": con_no, "gui_vi": gui_vi}
    assert gui_lai_dung_so(cho, thuc_thu) is la_gui_lai


def test_nguoi_xem_theo_ca_khong_thay_no_toan_phong_kham() -> None:
    goc: dict[str, Any] = {"tai_chinh": {"thu": 10, "khach_no_ky": {"dau": 1}}}
    assert gioi_han_tai_chinh_ca(goc)["tai_chinh"] == {"thu": 10, "khach_no_ky": None}
    assert goc["tai_chinh"]["khach_no_ky"] == {"dau": 1}, "không sửa bản gốc"
    # Bảng nợ đầu kỳ → cuối kỳ ở ngoài khối tổng cũng là nợ toàn phòng khám.
    bc = {"tong": {"thu": 10}, "khach_no_ky": {"dau": 1}}
    assert "khach_no_ky" not in gioi_han_tai_chinh_ca(bc)
    quyen = {"tai_chinh": True, "legacy": True}
    assert "khach_no_ky" not in gioi_han_theo_quyen(bc, quyen)
    assert "khach_no_ky" in gioi_han_theo_quyen(bc, {**quyen, "tai_chinh_day_du": True})


@pytest.mark.parametrize(
    ("vao", "ra"),
    [
        ("9999-12-31", date(2999, 12, 31)),  # kéo về mốc, cộng thêm ngày không tràn
        ("2999-12-31", date(2999, 12, 31)),
        ("0001-01-01", None),
        ("abc", None),
        (None, None),
    ],
)
def test_ngay_rac_khong_nem(vao: object, ra: date | None) -> None:
    assert doc_ngay_xem(vao) == ra
    tu_luc, den_luc, *_ = khung_ky(vao, vao)
    assert tu_luc < den_luc
    a, b = doc_khoang_ngay(vao, vao)
    assert a - timedelta(days=1) < b + timedelta(days=1)  # nơi gọi cộng trừ thêm ngày


def test_nut_hoan_ghi_dung_hinh_thuc_se_hoan() -> None:
    """Món trả bằng ví thì máy chủ hoàn TIỀN MẶT: nút không được ghi "Ví"."""
    dong = [
        {"hinh_thuc": h, "so_tien": n}
        for h, n in [("VI", 3), ("CASH", 2), ("QR", 5), ("TRANSFER", 1), (None, 4)]
    ]
    assert gom_theo_hinh_thuc(dong) == {"CASH": 9, "TRANSFER": 6}


def _r(room_id: str | None) -> dict[str, Any]:
    return {
        "order_id": "cd1",
        "visit_id": "v1",
        "patient_id": "k1",
        "ten": "Khách thử",
        "ma_bn": "BN1",
        "ten_dv": "Siêu âm",
        "so_tien": 500_000,
        "luc": None,
        "phong": "P1",
        "room_id": room_id,
        "ngay_luot": date(2026, 12, 20),
        "exec_status": "assigned",
        "luot_dong_luc": None,
        "hen_id": None,
        "hen_luc": None,
        "hen_ghi_chu": None,
        "luot_hom_nay": False,
        "phong_con_the": room_id is not None,
        "da_co_ket_qua": False,
        "doi_tac_nhan_mau": False,
    }


def test_link_sang_phong_dung_ngay_dung_dich_vu() -> None:
    d = _dong_cho_man(_r("p1"), True)
    assert d["phong_href"] == "/phong/p1?ngay=2026-12-20&chi_dinh=cd1"
    assert d["ly_do_khong_bam"] is None


def test_phong_khong_con_the_thi_khong_co_nut_ma_co_cau_vi_sao() -> None:
    """25/12/2026: nút dẫn tới màn phòng không có khách là nút cụt."""
    chua_phong = _r(None)
    ve_hom_nay = {**_r("p1"), "luot_hom_nay": True, "phong_con_the": False}
    mat_the = {**_r("p1"), "phong_con_the": False}
    cau = []
    for r in (chua_phong, ve_hom_nay, mat_the):
        d = _dong_cho_man(r, True)
        assert d["phong_href"] is None
        cau.append(d["ly_do_khong_bam"])
    assert all(cau) and len(set(cau)) == 3
