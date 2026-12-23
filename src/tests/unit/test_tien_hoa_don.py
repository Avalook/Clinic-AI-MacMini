"""Ô tiền màn Hoá đơn = dòng tiền một luật (chặng 1b-D). Số là số mẫu."""

from datetime import datetime
from typing import Any

from clinicai.core.clock import CLINIC_TZ
from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien
from clinicai.services.tai_chinh.doc.tien_hoa_don import theo_tai_khoan, tien_ky

LUC = datetime(2026, 12, 18, 9, tzinfo=CLINIC_TZ)
A = "aaaaaaaa-0000-0000-0000-000000000001"


def _sv(
    loai: str, so: int, ht: str | None, phieu: str, tk: str | None = None
) -> SuViecTien:
    return SuViecTien(
        loai,  # type: ignore[arg-type]
        LUC,
        so,
        ht,
        tk,
        phieu,
        "r" if loai == "HOAN" else None,
        None,
        "dich_vu",
        None,
    )


def test_doi_hinh_thuc_hom_sau_khong_doi_so_ngay_thu() -> None:
    """Thu 1tr chuyển khoản hôm nay; mai đổi sang tiền mặt. Kỳ = hôm nay: ô
    chuyển khoản vẫn 1tr (đường cũ đọc hình thức MỚI NHẤT → 0)."""
    hom_nay = [_sv("THU", 1_000_000, "TRANSFER", "p1", A)]
    assert tien_ky(hom_nay, {"p1"}, "TRANSFER")["da_thu"] == 1_000_000
    assert tien_ky(hom_nay, {"p1"}, "CASH")["da_thu"] == 0
    # Kỳ = ngày mai: chỉ có dòng đổi, hai ô bù nhau, tổng không đổi.
    mai = [
        _sv("DOI_HINH_THUC", -1_000_000, "TRANSFER", "p1", A),
        _sv("DOI_HINH_THUC", 1_000_000, "CASH", "p1"),
    ]
    assert tien_ky(mai, {"p1"}, "CASH")["da_thu"] == 1_000_000
    assert tien_ky(mai, {"p1"}, "TRANSFER")["da_thu"] == -1_000_000
    assert tien_ky(mai, {"p1"})["da_thu"] == 0


def test_chi_cong_phieu_dang_hien_va_tach_huy_hoan() -> None:
    ds = [
        _sv("THU", 500_000, "CASH", "p1"),
        _sv("HUY", -200_000, "CASH", "p2"),
        _sv("HOAN", -50_000, "CASH", "p1"),
        _sv("THU", 9_000_000, "CASH", "khong-hien"),
    ]
    assert tien_ky(ds, {"p1", "p2"}) == {
        "da_thu": 300_000,
        "gia_tri_huy": 200_000,
        "da_hoan": 50_000,
        "thu_rong": 250_000,
    }


def test_khong_ro_hinh_thuc_xep_tien_mat_nhu_bo_loc() -> None:
    ds = [_sv("THU", 70_000, None, "cu")]
    assert tien_ky(ds, {"cu"}, "CASH")["da_thu"] == 70_000
    assert tien_ky(ds, {"cu"}, "TRANSFER")["da_thu"] == 0


def test_tai_khoan_lay_ten_tu_phieu_va_khoan_hoan() -> None:
    ds = [
        _sv("THU", 300_000, "TRANSFER", "p1", A),
        _sv("HOAN", -40_000, "TRANSFER", "p1", A),
        _sv("THU", 100_000, "TRANSFER", "p2"),
    ]
    bills: list[dict[str, Any]] = [
        {"id": "p1", "tai_khoan_id": A, "ten_tai_khoan": "VCB · 01", "hoan": []},
        {"id": "p2", "tai_khoan_id": None, "hoan": []},
    ]
    ra = theo_tai_khoan(ds, bills)
    assert [(r["ten"], r["thu"], r["hoan"], r["thuc_thu"]) for r in ra] == [
        ("VCB · 01", 300_000, 40_000, 260_000),
        ("Chưa phân loại", 100_000, 0, 100_000),
    ]
    assert theo_tai_khoan(ds, bills, "CASH") == []
