"""Thuốc dùng theo chu kỳ kinh (Tuyền 26/11): đọc mốc "từ ngày X đến ngày Y" trong câu.

Phần ước tính ngày uống theo kỳ kinh (khung "Tính ngày uống theo kỳ kinh") đã gỡ cùng
đường máy suy số ngày (Tuyền 03/12, kế hoạch LIEU-NGAY việc 2).
"""

from __future__ import annotations

import pytest

from clinicai.services.thuoc.tach_cau import de_xuat_cach_dung


@pytest.mark.parametrize(
    ("cau", "moc"),
    [
        ("Uống từ ngày thứ 14 đến ngày 25 của chu kỳ kinh.", (14, 25)),
        (
            "Uống 1 viên/ngày bắt đầu từ ngày 1 chu kỳ kinh trong 21 ngày liên tiếp",
            (1, 21),
        ),
        ("Ngày 1 lần, mỗi lần 1 viên từ ngày 5 - 25 vòng kinh.", (5, 25)),
    ],
)
def test_doc_cau_chu_ky(cau: str, moc: tuple[int, int]) -> None:
    ct = de_xuat_cach_dung(cau)
    assert (ct.kieu, ct.tu_ngay, ct.den_ngay) == ("chu_ky", *moc)
