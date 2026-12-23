"""Chọn quầy lúc lập phiếu (tài chính 1c) — hàm thuần ``chon_quay``."""

from __future__ import annotations

from clinicai.services.tai_chinh.ghi.quay_lap_phieu import chon_quay


def test_dang_truc_tram_thu_lay_ca_cua_lich() -> None:
    assert chon_quay([("HN__T1_THUNGAN", "CHIEU")], "TOI") == (
        "CHIEU",
        "HN__T1_THUNGAN",
        "THEO_LICH_TRUC",
    )


def test_ca_full_lay_ca_dong_ho() -> None:
    assert chon_quay([("T2_XEPTHUOC__2", "FULL")], "SANG") == (
        "SANG",
        "T2_XEPTHUOC__2",
        "THEO_LICH_TRUC",
    )


def test_khong_truc_tram_thu_thi_ca_dong_ho_khong_tram() -> None:
    assert chon_quay([("BS_KHAM", "SANG")], "SANG") == ("SANG", None, "THU_NGAN_CHON")
    assert chon_quay([], "TOI") == ("TOI", None, "THU_NGAN_CHON")


def test_tram_thu_dau_tien_thang_tram_khac() -> None:
    vi_tri = [("BS_KHAM", "SANG"), ("T1_LETAN", "SANG")]
    assert chon_quay(vi_tri, "SANG")[1] == "T1_LETAN"
