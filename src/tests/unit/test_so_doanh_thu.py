"""Luật giá trị ghi nhận + ghi chênh của sổ doanh thu — phần thuần (chặng 2).

Ca DB (kịch bản thật theo ngày): ``test_tai_chinh_kb_*_db.py`` lớp ``doanh_thu``.
"""

from __future__ import annotations

from clinicai.services.tai_chinh.doc.doanh_thu import gom_doanh_thu
from clinicai.services.tai_chinh.gia_tri import (
    DongNguon,
    dung_nguon,
    gia_tri,
    kham_ghi_nhan,
)
from clinicai.services.tai_chinh.so_doanh_thu import can_ghi, loai_chenh

V = "11111111-1111-1111-1111-111111111111"


def _d(**kw: object) -> DongNguon:
    base: dict[str, object] = {
        "nguon_loai": "service_order",
        "nguon_id": "o1",
        "visit_id": V,
        "nhom": "DICH_VU",
        "ghi_nhan": True,
    }
    return DongNguon(**{**base, **kw})  # type: ignore[arg-type]


# ── gia_tri ────────────────────────────────────────────────────────────────


def test_chua_lam_xong_thi_0_du_da_thu() -> None:
    assert gia_tri(_d(ghi_nhan=False, da_thu=True, tien_thu=500), 800) == 0


def test_da_thu_lay_tien_sau_giam_tru_hoan() -> None:
    # KB1: siêu âm 1.200k giảm theo tỉ lệ còn 1.080k.
    assert gia_tri(_d(da_thu=True, tien_thu=1_080_000), 1_200_000) == 1_080_000


def test_chua_thu_lay_gia_niem_yet_roi_gia_cu() -> None:
    assert gia_tri(_d(), 2_000_000) == 2_000_000
    # Không còn trong hoá đơn tính lại (lần thu đã huỷ): giá ở lần thu gần nhất.
    assert gia_tri(_d(gia_cu=500_000), None) == 500_000
    assert gia_tri(_d(), None) == 0


def test_hoan_qua_so_thu_khong_am() -> None:
    assert gia_tri(_d(da_thu=True, tien_thu=-1), None) == 0


def test_buoi_lieu_trinh_lay_don_gia_chot_tru_khi_thu_le() -> None:
    assert gia_tri(_d(gia_lieu_trinh=600_000), 900_000) == 600_000
    assert gia_tri(_d(gia_lieu_trinh=600_000, da_thu=True, tien_thu=550_000), None) == (
        550_000
    )


def test_thuoc_chua_thu_khong_co_gia_tri() -> None:
    d = _d(nguon_loai="prescription", nhom="THUOC")
    assert gia_tri(d, 300_000) == 0


# ── kham_ghi_nhan (M1) ─────────────────────────────────────────────────────


def test_phi_kham_chi_ghi_khi_kham_xong_va_dong_chon_con_song() -> None:
    xong = {"kham_xong": True, "kham_song": ["g1"]}
    assert kham_ghi_nhan(f"exam-{V}", xong)
    assert kham_ghi_nhan(f"exam-{V}-selected-g1", xong)
    assert not kham_ghi_nhan(f"exam-{V}-selected-g2", xong), "dòng khám đã bỏ"
    assert not kham_ghi_nhan(f"exam-{V}", {"kham_xong": False})
    assert not kham_ghi_nhan(f"exam-{V}", None)


# ── dung_nguon ─────────────────────────────────────────────────────────────


def test_dung_nguon_ghep_viec_voi_tien_va_bo_chi_dinh_da_sang_luot_khac() -> None:
    viec = [
        {
            "loai": "service_order",
            "id": "o1",
            "visit_id": V,
            "xong": True,
            "gia_lt": None,
            "bo": False,
            "goi": None,
        }
    ]
    tien = [
        {"source_type": "service_order", "source_id": "o1", "visit_id": V,
         "da_thu": True, "tien_thu": 900, "gia_cu": 1000, "giu": 900, "cho": 0},
        # chỉ định đã mang sang lượt khác: lượt ấy tự tính, không gắn vào lượt này
        {"source_type": "service_order", "source_id": "o9", "visit_id": V,
         "da_thu": True, "tien_thu": 50, "gia_cu": 50, "giu": 50, "cho": 0},
        {"source_type": "prescription", "source_id": "rx", "visit_id": V,
         "da_thu": False, "tien_thu": 0, "gia_cu": 300, "giu": 0, "cho": 0},
        {"source_type": "exam", "source_id": f"exam-{V}", "visit_id": V,
         "da_thu": True, "tien_thu": 200, "gia_cu": 200, "giu": 200, "cho": 0},
    ]  # fmt: skip
    kham = {V: {"kham_xong": True, "kham_song": []}}
    ds = {(d.nguon_loai, d.nguon_id): d for d in dung_nguon(viec, tien, kham)}
    assert set(ds) == {
        ("service_order", "o1"),
        ("prescription", "rx"),
        ("exam", f"exam-{V}"),
    }
    assert ds[("service_order", "o1")].tien_thu == 900
    assert not ds[("prescription", "rx")].ghi_nhan, "thuốc của lần thu đã huỷ"
    assert (
        ds[("exam", f"exam-{V}")].ghi_nhan and ds[("exam", f"exam-{V}")].nhom == "KHAM"
    )


def test_buoi_lieu_trinh_vao_nhom_lieu_trinh() -> None:
    viec = [
        {
            "loai": "service_order",
            "id": "o1",
            "visit_id": V,
            "xong": True,
            "gia_lt": 600,
            "bo": False,
            "goi": None,
        }
    ]
    (d,) = dung_nguon(viec, [], {})
    assert (d.nhom, d.gia_lieu_trinh) == ("LIEU_TRINH", 600)


# ── loai_chenh / can_ghi ───────────────────────────────────────────────────


def test_loai_chenh() -> None:
    assert loai_chenh(None, 0, truoc_moc=False) is None
    assert loai_chenh(500, 500, truoc_moc=False) is None
    assert loai_chenh(None, 500, truoc_moc=False) == "GHI_NHAN"
    assert loai_chenh(0, 500, truoc_moc=False) == "GHI_NHAN"
    assert loai_chenh(500, 0, truoc_moc=False) == "DAO"
    assert loai_chenh(500, 300, truoc_moc=False) == "GIAM_TRU"
    assert loai_chenh(300, 500, truoc_moc=False) == "DIEU_CHINH"


def test_nguon_truoc_moc_lan_dau_la_dau_ky_lan_sau_binh_thuong() -> None:
    assert loai_chenh(None, 500, truoc_moc=True) == "DAU_KY"
    assert loai_chenh(500, 0, truoc_moc=True) == "DAO"


def test_can_ghi_nguon_bien_mat_ve_0_va_khong_doi_thi_im() -> None:
    hien = {("service_order", "o1"): (_d(), 800)}
    cuoi = {
        ("service_order", "o1"): {"so_du_nguon": 800, "visit_id": V, "nhom": "DICH_VU"},
        ("prescription", "rx"): {"so_du_nguon": 300, "visit_id": V, "nhom": "THUOC"},
    }
    assert can_ghi(hien, cuoi, {}) == [
        (V, "prescription", "rx", "THUOC", "DAO", -300, 0)
    ]


def test_can_ghi_lam_xong_truoc_thu_sau_co_giam_gia_la_giam_tru() -> None:
    # M2: ngày làm xong ghi 1.200k niêm yết; ngày thu có giảm còn 1.080k.
    hien = {("service_order", "o1"): (_d(da_thu=True, tien_thu=1_080_000), 1_080_000)}
    cuoi = {
        ("service_order", "o1"): {
            "so_du_nguon": 1_200_000,
            "visit_id": V,
            "nhom": "DICH_VU",
        }
    }
    assert can_ghi(hien, cuoi, {}) == [
        (V, "service_order", "o1", "DICH_VU", "GIAM_TRU", -120_000, 1_080_000)
    ]


# ── gom_doanh_thu ──────────────────────────────────────────────────────────


def test_gom_doanh_thu_gop_giam_thuan() -> None:
    kq = gom_doanh_thu(
        [
            {"nhom": "DICH_VU", "loai": "GHI_NHAN", "tien": 2_000_000},
            {"nhom": "DICH_VU", "loai": "GIAM_TRU", "tien": -120_000},
            {"nhom": "THUOC", "loai": "GHI_NHAN", "tien": 500_000},
            {"nhom": "THUOC", "loai": "DAO", "tien": -500_000},
        ]
    )
    assert kq["theo_nhom"]["DICH_VU"] == {
        "gop": 2_000_000,
        "giam_tru": 120_000,
        "thuan": 1_880_000,
    }
    assert kq["tong"] == {"gop": 2_500_000, "giam_tru": 620_000, "thuan": 1_880_000}
