"""Luật "phân ca nào thì sửa được ca đó" ở quầy thuốc (Tuyền 08/12/2026) — phần thuần.

Giờ ca như prod Hào Nam 08/12: Sáng 08:00–13:00, Chiều 13:00–17:30, Tối 17:30–23:59.
Ân hạn quầy: 30 phút trước, 60 phút sau ca.
"""

from __future__ import annotations

from datetime import date

from clinicai.permissions.kho_quay import QuyenKhoQuay, ca_dang_truc, sua_lan_duoc

BANG = {
    "SANG": (8 * 60, 13 * 60),
    "CHIEU": (13 * 60, 17 * 60 + 30),
    "TOI": (17 * 60 + 30, 23 * 60 + 59),
}
HOM_NAY = date(2026, 12, 8)
HOM_QUA = date(2026, 12, 7)


def _p(gio: int, phut: int = 0) -> int:
    return gio * 60 + phut


def test_trong_ca_sang_la_dang_truc() -> None:
    kq = ca_dang_truc([(HOM_NAY, "SANG")], HOM_NAY, _p(9), BANG)
    assert kq == {(HOM_NAY, "SANG")}


def test_ngoai_ca_sang_luc_15h_khong_truc() -> None:
    assert ca_dang_truc([(HOM_NAY, "SANG")], HOM_NAY, _p(15), BANG) == frozenset()


def test_an_han_30_phut_truoc_ca() -> None:
    assert ca_dang_truc([(HOM_NAY, "SANG")], HOM_NAY, _p(7, 30), BANG)
    assert not ca_dang_truc([(HOM_NAY, "SANG")], HOM_NAY, _p(7, 29), BANG)


def test_an_han_60_phut_sau_ca() -> None:
    # Khoảng nửa mở như mọi ca (`core.shifts.covers`): 13:00 + 60' = tới trước 14:00.
    assert ca_dang_truc([(HOM_NAY, "SANG")], HOM_NAY, _p(13, 59), BANG)
    assert not ca_dang_truc([(HOM_NAY, "SANG")], HOM_NAY, _p(14), BANG)


def test_ca_toi_hom_qua_keo_qua_nua_dem() -> None:
    # Tối hôm qua hết 23:59 + 60 phút → 00:59 hôm nay vẫn còn trong ca của hôm qua.
    assert ca_dang_truc([(HOM_QUA, "TOI")], HOM_NAY, _p(0, 30), BANG) == {
        (HOM_QUA, "TOI")
    }
    assert not ca_dang_truc([(HOM_QUA, "TOI")], HOM_NAY, _p(1, 30), BANG)


def test_ca_sang_hom_qua_khong_tinh_cho_hom_nay() -> None:
    assert not ca_dang_truc([(HOM_QUA, "SANG")], HOM_NAY, _p(9), BANG)


def test_ca_full_la_ca_dang_dien_ra() -> None:
    assert ca_dang_truc([(HOM_NAY, "FULL")], HOM_NAY, _p(10), BANG) == {
        (HOM_NAY, "SANG")
    }
    # 13:30: còn ân hạn ca Sáng và đang ca Chiều.
    assert ca_dang_truc([(HOM_NAY, "FULL")], HOM_NAY, _p(13, 30), BANG) == {
        (HOM_NAY, "SANG"),
        (HOM_NAY, "CHIEU"),
    }


def test_lich_cu_hon_hom_qua_bo_qua() -> None:
    assert not ca_dang_truc([(date(2026, 12, 1), "TOI")], HOM_NAY, _p(20), BANG)


def test_khong_co_lich_thi_rong() -> None:
    assert ca_dang_truc([], HOM_NAY, _p(9), BANG) == frozenset()


TRUC_SANG = QuyenKhoQuay(False, True, ((HOM_NAY, "SANG"),))
NGOAI_CA = QuyenKhoQuay(False, False, ())
THU_KHO = QuyenKhoQuay(True, True, ())


def test_lan_nhap_ai_dang_truc_cung_lam_tiep() -> None:
    assert sua_lan_duoc(TRUC_SANG, "NHAP", (HOM_QUA, "TOI"))
    assert not sua_lan_duoc(NGOAI_CA, "NHAP", (HOM_NAY, "SANG"))


def test_lan_chot_chi_dung_ngay_ca() -> None:
    assert sua_lan_duoc(TRUC_SANG, "CHOT", (HOM_NAY, "SANG"))
    assert not sua_lan_duoc(TRUC_SANG, "CHOT", (HOM_NAY, "TOI"))
    assert not sua_lan_duoc(TRUC_SANG, "CHOT", (HOM_QUA, "SANG"))


def test_thu_kho_sua_moi_lan() -> None:
    assert sua_lan_duoc(THU_KHO, "CHOT", (HOM_QUA, "TOI"))
