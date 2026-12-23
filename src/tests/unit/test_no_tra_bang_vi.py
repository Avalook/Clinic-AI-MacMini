"""Nợ trả bằng ví không phải "Nợ thu được": tiền đã vào két ở lần thu gốc.

    scripts/test-nhanh.sh src/tests/unit/test_no_tra_bang_vi.py

Trước 23/12/2026 phiếu ``VI`` rơi vào cột chuyển khoản của "Nợ thu được" — báo cáo
nói có tiền chuyển khoản về trong khi sao kê không có dòng nào.
"""

from __future__ import annotations

from typing import Any

import pytest

from clinicai.services.so_no_service import PHAI_THU, gom_so_no_ky
from clinicai.services.tai_chinh.doc.dong_cuoi_ngay import tien_tra_no


def _dong(ht: str) -> dict[str, Any]:
    return {
        "chieu": PHAI_THU,
        "loai": "THU",
        "so_tien": -200_000,
        "lan_thu_tien": 200_000,
        "lan_thu_ht": ht,
        "phan": "[]",
        "luc": 1,
    }


@pytest.mark.parametrize(
    ("ht", "thu", "dieu_chinh"),
    [("CASH", (200_000, 0), 0), ("TRANSFER", (0, 200_000), 0), ("VI", (0, 0), 200_000)],
)
def test_no_giam_tinh_dung_cho(ht: str, thu: tuple[int, int], dieu_chinh: int) -> None:
    o = gom_so_no_ky([_dong(ht)])[PHAI_THU]
    assert (o["thu"]["tien_mat"], o["thu"]["chuyen_khoan"]) == thu
    assert (o["thu"]["tong"], o["thu"]["giam_gia"]) == (sum(thu), 0)
    assert o["dieu_chinh"] == dieu_chinh, "nợ vẫn phải giảm đủ 200k"


def test_danh_sach_no_thu_duoc_bo_phieu_vi() -> None:
    ds = tien_tra_no([_dong("VI"), _dong("CASH")])
    assert [d["lan_thu_ht"] for d in ds] == ["CASH"]
