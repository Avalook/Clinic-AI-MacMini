"""Hàm thuần "còn bán được" (`thuoc.het_hang`) + khoá đường cũ "giao không lô"
(30/11/2026). Không cần DB."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.services.don_vi_thuoc import BangDonVi, DonViBan, QuyDoiDong
from clinicai.services.thuoc.het_hang import (
    HET,
    LoBan,
    TonThuoc,
    chia_lo,
    chon_lo_giao,
    con_ban_duoc,
    ly_do_khoa_dong,
    sua_so_mo_khoa,
)

D = Decimal
VIEN = QuyDoiDong(don_vi="viên", he_so_dong=None, bang=BangDonVi(goc="viên"))


def _lo(i: str, so: int, noi: str = "QUAY", han: int = 1, unit: str = "viên") -> LoBan:
    return LoBan(i, f"L{i}", date(2030, 1, han), unit, noi, D(so))


def test_giu_an_quay_truoc_roi_tran_sang_kho() -> None:
    ton = TonThuoc(lo=[_lo("q", 2), _lo("k", 5, "KHO")], giu=[(D(3), "viên")])
    _, san = chia_lo(ton, VIEN)
    assert san == {"QUAY": D(0), "KHO": D(4)}
    assert con_ban_duoc(ton, VIEN) == 4
    assert con_ban_duoc(ton, VIEN, [(D(4), "viên")]) == 0  # dòng trước cùng lượt


def test_chon_lo_quay_truoc_kho_sau_thieu_thi_tu_choi() -> None:
    ton = TonThuoc(lo=[_lo("q", 2), _lo("k1", 3, "KHO", 1), _lo("k2", 9, "KHO", 2)])
    assert [(b.id, s) for b, s in chon_lo_giao(ton, VIEN, D(4))] == [
        ("q", D(2)),
        ("k1", D(2)),
    ]
    with pytest.raises(ConflictError, match="Hết ở quầy và kho"):
        chon_lo_giao(ton, VIEN, D(15))


def test_lo_khac_don_vi_doi_theo_he_so_lo_khong_doi_duoc_bo_qua() -> None:
    bang = BangDonVi(goc="viên", dong={"hộp": DonViBan("hộp", D(60), None, True)})
    hop = QuyDoiDong(don_vi="hộp 60 viên", he_so_dong=D(60), bang=bang)
    ton = TonThuoc(lo=[_lo("h", 2, unit="hộp"), _lo("v", 30), _lo("x", 9, unit="lọ")])
    assert con_ban_duoc(ton, hop) == D("2.5")  # 2 hộp + 30 viên; "lọ" bỏ qua
    assert ly_do_khoa_dong(ton, hop, D(3)) == (
        "Chỉ còn 150 viên — sửa số lượng còn 150 viên để thu"
    )
    assert ly_do_khoa_dong(ton, hop, D(2)) is None


def test_het_va_khong_tach_le_duoc() -> None:
    assert ly_do_khoa_dong(TonThuoc(), VIEN, D(1)) == HET
    bang = BangDonVi(goc="ml", dong={"thùng": DonViBan("thùng", D(3000), None, True)})
    ml = QuyDoiDong(don_vi="ml", he_so_dong=D(1), bang=bang)
    ton = TonThuoc(lo=[_lo("t", 5, unit="thùng")])
    assert con_ban_duoc(ton, ml) == 15000
    assert "không tách lẻ" in (ly_do_khoa_dong(ton, ml, D(1)) or "")


def test_sua_so_mo_khoa_chi_khi_chi_con_mot_phan() -> None:
    """Cờ cho ô số lượng ở quầy (30/11): chỉ "Chỉ còn N" mới mở được bằng hạ số."""
    con_hai = TonThuoc(lo=[_lo("q", 2)])
    assert sua_so_mo_khoa(con_hai, VIEN, D(4)) is True  # "Chỉ còn 2 viên"
    assert sua_so_mo_khoa(con_hai, VIEN, D(2)) is False  # không khoá
    assert sua_so_mo_khoa(TonThuoc(), VIEN, D(1)) is False  # Hết ở quầy và kho
    # Thiếu hệ số đơn vị: lô "lọ" không đổi được về viên → hạ số không giúp gì.
    lo_la = TonThuoc(lo=[_lo("x", 9, unit="lọ")])
    assert ly_do_khoa_dong(lo_la, VIEN, D(1)) not in (None, HET)
    assert sua_so_mo_khoa(lo_la, VIEN, D(1)) is False
    # Đủ số mà lô không tách lẻ (thùng 3000 ml bán 1 ml).
    bang = BangDonVi(goc="ml", dong={"thùng": DonViBan("thùng", D(3000), None, True)})
    ml = QuyDoiDong(don_vi="ml", he_so_dong=D(1), bang=bang)
    assert sua_so_mo_khoa(TonThuoc(lo=[_lo("t", 5, unit="thùng")]), ml, D(1)) is False


def test_khong_con_duong_nao_ghi_no_chua_gan_lo_moi() -> None:
    """Luật 2 (đường cũ phải chết): từ 30/11 không code nào trong app ghi dòng mới
    vào `thuoc_giao_chua_gan_lo` — chỉ còn gán lô / huỷ cho nợ cũ."""
    goc = Path(__file__).resolve().parents[2] / "clinicai"
    ghi = re.compile(r"INSERT\s+INTO\s+(public\.)?thuoc_giao_chua_gan_lo", re.I)
    co = [str(f) for f in goc.rglob("*.py") if ghi.search(f.read_text("utf-8"))]
    assert co == []
