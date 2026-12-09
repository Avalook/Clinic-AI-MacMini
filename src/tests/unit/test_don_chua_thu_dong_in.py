"""Dòng bản in ĐƠN THUỐC CHƯA THU (bảng A4: tên · đơn giá · số lượng · thành tiền).

Dòng hết hàng (khoá) in lý do, KHÔNG in giá — cả đơn giá lẫn thành tiền, kẻo khách
tưởng thuốc đó đã tính vào tạm tính. Không còn cách dùng / lưu ý (Tuyền 09/12/2026).
"""

from __future__ import annotations

from decimal import Decimal

from clinicai.services.bill_service import DongHoaDon
from clinicai.services.thuoc.don_chua_thu import dong_in


def _dong(ly_do_khoa: str | None) -> DongHoaDon:
    return DongHoaDon(
        source_type="prescription",
        source_id="p1",
        ten="Vitcofol",
        so_luong=Decimal("2"),
        don_vi="hộp",
        don_gia=Decimal("220000"),
        thanh_tien=Decimal("440000"),
        ben_thu="phong_kham",
        ly_do_khoa=ly_do_khoa,
    )


def test_dong_ban_duoc_co_du_bon_cot() -> None:
    assert dong_in(_dong(None)) == {
        "ten": "Vitcofol",
        "so_luong": 2.0,
        "don_vi": "hộp",
        "don_gia": 220000,
        "thanh_tien": 440000,
        "ly_do_khoa": None,
    }


def test_dong_het_hang_khong_in_gia() -> None:
    d = dong_in(_dong("Hết ở quầy và kho — không thu"))
    assert d["don_gia"] is None
    assert d["thanh_tien"] is None
    assert d["ly_do_khoa"] == "Hết ở quầy và kho — không thu"
