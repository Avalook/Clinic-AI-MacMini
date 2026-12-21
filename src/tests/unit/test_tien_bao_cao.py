"""Ô tiền Báo cáo cuối ngày đọc dòng tiền một luật (1b-E) — hàm thuần."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from clinicai.core.clock import CLINIC_TZ
from clinicai.services.tai_chinh.doc.dong_tien import LoaiTien, SuViecTien
from clinicai.services.tai_chinh.doc.tien_bao_cao import huy_cua_phieu, tien_bao_cao

D = date(2026, 12, 1)
LUC = datetime(2026, 12, 1, 10, tzinfo=CLINIC_TZ)
HOM_SAU = LUC + timedelta(days=1)


def _v(
    loai: LoaiTien,
    luc: datetime,
    so: int,
    ht: str | None,
    cyc: str = "c1",
    tk: str | None = None,
    co_so: str | None = None,
) -> SuViecTien:
    return SuViecTien(loai, luc, so, ht, tk, cyc, None, "v1", "dich_vu", "nv", co_so)


# Thu 500k tiền mặt hôm D, hôm sau đổi sang chuyển khoản.
THU = _v("THU", LUC, 500_000, "CASH")
DOI = [
    _v("DOI_HINH_THUC", HOM_SAU, -500_000, "CASH"),
    _v("DOI_HINH_THUC", HOM_SAU, 500_000, "TRANSFER", tk="tk1"),
]


def _ht(bc: dict[str, Any]) -> dict[str, int]:
    return {o["ma"]: o["thuc_thu"] for o in bc["theo_hinh_thuc"]}


def test_doi_hinh_thuc_hom_sau_khong_lam_doi_so_ngay_thu() -> None:
    ngay_thu = tien_bao_cao([THU], tu=D, den=D)
    assert _ht(ngay_thu)["CASH"] == 500_000
    assert _ht(ngay_thu)["TRANSFER"] == 0
    assert ngay_thu["theo_tai_khoan"] == []
    # Ngày đổi: tiền mặt ra, chuyển khoản vào — tổng thực thu ngày đó bằng 0.
    hom_sau = D + timedelta(days=1)
    ngay_doi = tien_bao_cao(DOI, tu=hom_sau, den=hom_sau, ten_tai_khoan={"tk1": "VCB"})
    assert _ht(ngay_doi) == {"CASH": -500_000, "TRANSFER": 500_000}
    assert ngay_doi["tong"]["thuc_thu"] == 0
    assert [(o["ten"], o["thuc_thu"]) for o in ngay_doi["theo_tai_khoan"]] == [
        ("VCB", 500_000)
    ]


def test_khoang_hai_ngay_moi_ngay_mot_dong_cong_bang_tong() -> None:
    bc = tien_bao_cao([THU, *DOI], tu=D, den=D + timedelta(days=1))
    assert [o["thuc_thu"] for o in bc["theo_ngay"]] == [500_000, 0]
    assert sum(o["thuc_thu"] for o in bc["theo_ngay"]) == bc["tong"]["thuc_thu"]
    assert sum(_ht(bc).values()) == bc["tong"]["thuc_thu"] == 500_000


def test_huy_va_hoan_la_so_duong_va_tru_vao_thuc_thu() -> None:
    ds = [
        THU,
        _v("THU", LUC, 300_000, "TRANSFER", cyc="c2", tk="tk1"),
        _v("HUY", LUC, -300_000, "TRANSFER", cyc="c2", tk="tk1"),
        _v("HOAN", LUC, -100_000, "CASH"),
    ]
    t = tien_bao_cao(ds, tu=D, den=D)["tong"]
    assert (t["thu"], t["huy"], t["hoan"], t["thuc_thu"]) == (
        800_000,
        300_000,
        100_000,
        400_000,
    )
    assert (t["so_phieu_thu"], t["so_phieu_huy"], t["so_phieu_hoan"]) == (2, 1, 1)
    assert huy_cua_phieu(ds) == {"c2": 300_000}


def test_khong_ro_hinh_thuc_vao_dong_khac_chi_khi_co() -> None:
    assert "KHAC" not in _ht(tien_bao_cao([THU], tu=D, den=D))
    bc = tien_bao_cao([THU, _v("THU", LUC, 70_000, None, cyc="c3")], tu=D, den=D)
    assert _ht(bc)["KHAC"] == 70_000
    assert sum(_ht(bc).values()) == bc["tong"]["thuc_thu"]
