"""Báo cáo tổng hợp kho thuốc — hàm thuần chia ba bảng Kho / Quầy / Tổng."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from clinicai.services.thuoc.bao_cao_tong_hop import ba_bang


def _hang(noi: str, lo: str = "L1", **so: Any) -> dict[str, Any]:
    return {
        "drug_catalog_id": "d1",
        "ten": so.pop("ten", "Aspilet"),
        "noi_chua": noi,
        "so_lo": lo,
        "han_dung": so.pop("han", date(2028, 7, 2)),
        "don_vi": "viên",
        "ton_dau": Decimal(0),
        "ton_cuoi": Decimal(0),
        "so_nhap": Decimal(0),
        "so_chuyen": Decimal(0),
        "so_xuat": Decimal(0),
    } | {k: Decimal(v) for k, v in so.items()}


def _so(d: dict[str, Any]) -> tuple[int, ...]:
    """Năm con số của dòng; mọi số trong bài là số nguyên nên đổi int không mất gì."""
    so = [d[k] for k in ("dau", "nhap", "xuat", "khac", "cuoi")]
    assert all(x == int(x) for x in so)
    return tuple(int(x) for x in so)


def test_nhap_kho_chuyen_quay_ban_chia_dung_ba_bang() -> None:
    # Kho: đầu 5, nhập 20, chuyển ra quầy 8 → cuối 17.
    # Quầy: đầu 2, nhận 8, bán 3 → cuối 7.
    kq = ba_bang(
        [
            _hang("KHO", ton_dau=5, so_nhap=20, so_chuyen=-8, ton_cuoi=17),
            _hang("QUAY", ton_dau=2, so_chuyen=8, so_xuat=3, ton_cuoi=7),
        ]
    )
    assert [_so(d) for d in kq["kho"]] == [(5, 20, 8, 0, 17)]
    assert [_so(d) for d in kq["quay"]] == [(2, 8, 3, 0, 7)]
    # Tổng: chuyển nội bộ triệt tiêu, không phải nhập / xuất.
    assert [_so(d) for d in kq["tong"]] == [(7, 20, 3, 0, 24)]


def test_dieu_chinh_huy_khach_tra_vao_cot_khac_de_dong_luon_khop() -> None:
    # Quầy: đầu 10, bán 4, huỷ 1, khách trả 2 → cuối 7; "khác" = −1 + 2 = 1.
    kq = ba_bang([_hang("QUAY", ton_dau=10, so_xuat=4, ton_cuoi=7)])
    (d,) = kq["quay"]
    assert _so(d) == (10, 0, 4, 1, 7)
    assert d["dau"] + d["nhap"] - d["xuat"] + d["khac"] == d["cuoi"]


def test_lo_da_ve_0_van_co_dong_o_ca_ba_bang() -> None:
    kq = ba_bang([_hang("KHO"), _hang("QUAY")])
    for bang in ("kho", "quay", "tong"):
        assert [_so(d) for d in kq[bang]] == [(0, 0, 0, 0, 0)]


def test_khac_lo_khac_dong_va_xep_theo_ten_roi_han_khong_han_cuoi() -> None:
    kq = ba_bang(
        [
            _hang("QUAY", "B", han=None, ton_cuoi=1, ton_dau=1),
            _hang("QUAY", "A", han=date(2029, 1, 1), ton_cuoi=1, ton_dau=1),
            _hang("QUAY", "C", han=date(2027, 1, 1), ton_cuoi=1, ton_dau=1),
            _hang("QUAY", "Z", ten="aktiv", ton_cuoi=1, ton_dau=1),
        ]
    )
    assert [d["so_lo"] for d in kq["quay"]] == ["Z", "C", "A", "B"]
    assert kq["kho"] == []
