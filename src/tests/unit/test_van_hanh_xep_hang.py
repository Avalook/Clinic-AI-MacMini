"""Báo cáo vận hành: mỗi lịch, mỗi lượt, mỗi khách xét nghiệm vào đúng hàng."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest

from clinicai.services.van_hanh.bac_si import theo_bac_si_ca
from clinicai.services.van_hanh.tra_ket_qua import buoc_tai_phong_kham
from clinicai.services.van_hanh.xep_hang import (
    COT,
    TRA_KET_QUA,
    TRONG_CA,
    TRUOC_CA,
    dem,
    hang_cua_khach_xn,
    hang_cua_lich,
    hang_cua_luot,
    nhom_benh_cua,
)
from clinicai.services.xet_nghiem.trang_thai import NHAN, buoc_tra_ket_qua

H = date(2026, 12, 22)


def _lich(**k: Any) -> dict[str, Any]:
    goc = {
        "ngay": H,
        "status": "CONFIRMED",
        "da_doi_ngay": False,
        "bac_si_hen": True,
        "khach_cu": True,
        "ket_qua_goi": None,
        "da_den": False,
    }
    return {**goc, **k}


@pytest.mark.parametrize(
    ("lich", "co", "khong"),
    [
        ({}, {"bs_hen", "chua_goi", "chot", "chua_den"}, {"goi"}),
        ({"ket_qua_goi": "DA_LIEN_HE"}, {"goi", "goi_den", "chot"}, {"chua_goi"}),
        ({"ket_qua_goi": "CHUA_NGHE_MAY"}, {"goi", "goi_chua_biet"}, {"goi_den"}),
        ({"ket_qua_goi": "TU_CHOI"}, {"goi", "goi_bo"}, {"goi_den"}),
        # Huỷ hoặc dời mà không ghi cuộc gọi: vẫn là đã liên hệ, không "chưa gọi".
        ({"status": "CANCELLED"}, {"goi", "goi_bo"}, {"chot", "chua_goi", "chua_den"}),
        ({"da_doi_ngay": True}, {"goi", "goi_chuyen"}, {"chot", "goi_bo", "khong_den"}),
        # Dời sang ngày khác rồi mới huỷ: với ngày cũ vẫn là chuyển lịch.
        ({"da_doi_ngay": True, "status": "CANCELLED"}, {"goi_chuyen"}, {"goi_bo"}),
        ({"bac_si_hen": False}, {"khach_cu", "chot"}, {"moi", "bs_hen", "chua_goi"}),
        ({"bac_si_hen": False, "khach_cu": False}, {"moi", "chot"}, {"khach_cu"}),
        (
            {"bac_si_hen": False, "khach_cu": False, "status": "CANCELLED"},
            {"moi", "moi_bo"},
            {"chot"},
        ),
        ({"da_den": True, "status": "CHECKED_IN"}, {"chot"}, {"chua_den", "khong_den"}),
        ({"status": "NO_SHOW"}, {"chot", "khong_den"}, {"chua_den"}),
        ({"ngay": H - timedelta(days=1)}, {"khong_den"}, {"chua_den"}),
        ({"ngay": H + timedelta(days=1)}, {"chua_den"}, {"khong_den"}),
    ],
)
def test_lich_vao_dung_hang(
    lich: dict[str, Any], co: set[str], khong: set[str]
) -> None:
    hang = hang_cua_lich(_lich(**lich), H)
    assert co <= hang and not khong & hang


def test_bang_truoc_ca_cong_khop() -> None:
    """Cộng các hàng con ra hàng cha; chốt = tổng trừ huỷ và dời."""
    ds = [
        _lich(bac_si_hen=b, khach_cu=c, status=s, da_doi_ngay=d, ket_qua_goi=g)
        for b in (True, False)
        for c in (True, False)
        for s in ("CONFIRMED", "CANCELLED", "NO_SHOW", "DOCTOR_DECLINED")
        for d in (True, False)
        for g in (None, "DA_LIEN_HE", "HEN_GOI_LAI", "CAN_BAC_SI")
    ]
    ma = [m for m, _ in COT]
    muc = [(hang_cua_lich(x, H), ma[i % 4]) for i, x in enumerate(ds)]
    so = {h["ma"]: h["so"] for h in dem(TRUOC_CA, muc)}
    for c in ("tong", *ma):
        s = {k: v[c] for k, v in so.items()}
        assert s["bs_hen"] == s["goi"] + s["chua_goi"]
        con = s["goi_den"] + s["goi_chuyen"] + s["goi_bo"] + s["goi_chua_biet"]
        assert s["goi"] == con
        bo = s["goi_chuyen"] + s["goi_bo"] + s["khach_cu_bo"] + s["moi_bo"]
        assert s["chot"] == s["bs_hen"] + s["khach_cu"] + s["moi"] - bo
    for h in so.values():
        assert h["tong"] == sum(h[m] for m in ma)


def test_luot_vao_dung_hang() -> None:
    goc = {"status": "IN_PROGRESS", "kham_xong": False, "co_hen": True, "ca": "TOI"}
    assert hang_cua_luot(goc) == {"da_den", "co_hen", "dang_kham", "ca_TOI"}
    xong = hang_cua_luot({**goc, "kham_xong": True, "co_hen": False})
    assert xong == {"da_den", "khong_hen", "kham_xong", "ca_TOI"}
    ve = hang_cua_luot({**goc, "status": "INCOMPLETE"})
    assert "ve_giua_chung" in ve and "dang_kham" not in ve


@pytest.mark.parametrize(
    ("buoc", "da_bao", "hoi", "cuoi"),
    [
        ([0, 0], False, False, "xn_khong"),
        ([3, 1], False, False, "xn_chua_co"),
        ([3, 0], False, False, "xn_da_tra"),
        ([3, 2], False, False, "xn_chua_tra"),
        ([2], True, False, "xn_da_tra"),
        ([2], False, True, "xn_hoi_bs"),
        ([3], False, True, "xn_da_tra"),
    ],
)
def test_khach_xet_nghiem(buoc: list[int], da_bao: bool, hoi: bool, cuoi: str) -> None:
    hang = hang_cua_khach_xn(buoc, da_bao=da_bao, hoi_bac_si=hoi)
    la = {"xn_khong", "xn_chua_co", "xn_da_tra", "xn_chua_tra", "xn_hoi_bs"}
    assert hang & la == {cuoi} and "xn" in hang
    assert ("xn_lam" in hang) is (cuoi != "xn_khong")


def test_buoc_tra_ket_qua() -> None:
    co = {ma: buoc_tra_ket_qua(ma) for ma in NHAN}
    assert {ma for ma, b in co.items() if b == 3} == {"DA_GUI", "DA_DONG"}
    assert buoc_tra_ket_qua("rác") == 0
    r = {"co_kq": False, "dang_lam": False, "da_gui": False, "tra_luc_ve": None}
    assert buoc_tai_phong_kham(r) == 0
    assert buoc_tai_phong_kham({**r, "dang_lam": True}) == 1
    assert buoc_tai_phong_kham({**r, "co_kq": True}) == 2
    assert buoc_tai_phong_kham({**r, "co_kq": True, "tra_luc_ve": True}) == 3


def test_ma_hang_khong_trung_va_nhom_benh() -> None:
    ma = [h.ma for h in (*TRUOC_CA, *TRONG_CA, *TRA_KET_QUA)]
    assert len(ma) == len(set(ma))
    assert (nhom_benh_cua("SAN_1"), nhom_benh_cua("SAN_CHAU")) == ("thai", "noi_tiet")
    assert (nhom_benh_cua("HIEM_MUON"), nhom_benh_cua(None), nhom_benh_cua("la")) == (
        "hiem_muon",
        "khac",
        "khac",
    )


def test_bac_si_theo_ca() -> None:
    ds = theo_bac_si_ca(
        [
            {"bac_si_id": "1", "bac_si": "BS A", "ca": "SANG"},
            {"bac_si_id": "1", "bac_si": "BS A", "ca": "TOI"},
            {"bac_si_id": None, "bac_si": None, "ca": "TOI"},
        ]
    )
    assert [(d["ten"], d["tong"], d["ca"]["TOI"]) for d in ds] == [
        ("BS A", 2, 1),
        ("Chưa rõ bác sĩ", 1, 1),
    ]
