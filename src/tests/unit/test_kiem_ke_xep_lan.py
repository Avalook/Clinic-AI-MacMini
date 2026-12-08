"""Xếp phiếu kiểm kê thành LẦN cho màn (`services/kiem_ke/danh_sach.xep_lan`).

Tuyền 08/12: lần chốt muộn nhất của ngày là ★ cuối ngày; đầu ngày = ★ hôm trước
(không nhãn "Đầu ngày" trên lần nào của hôm nay)."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from clinicai.services.kiem_ke.danh_sach import CUOI_NGAY, DANG_DEM, DAU_NGAY, xep_lan

D = date(2026, 12, 8)
SAO = CUOI_NGAY
DAU = DAU_NGAY


def _p(
    id_: str,
    gio: int | None,
    *,
    truoc: str | None = None,
    loai: str = "KIEM_KE",
    ngay: date = D,
) -> dict[str, Any]:
    return {
        "id": id_,
        "ngay": ngay,
        "loai": loai,
        "phieu_truoc_id": truoc,
        "trang_thai": "NHAP" if gio is None else "CHOT",
        "chot_luc": None
        if gio is None
        else datetime(2026, 12, 8, gio, tzinfo=timezone.utc),
    }


def _theo(rows: list[dict[str, Any]]) -> dict[str, tuple[Any, Any, Any]]:
    return {r["id"]: (r["goc_id"], r["lan_thu"], r["nhan_lan"]) for r in xep_lan(rows)}


def test_mot_lan_la_sao_cuoi_ngay() -> None:
    assert _theo([_p("a", 3)]) == {"a": ("a", 1, SAO)}


def test_thu_tu_theo_gio_chot_khong_theo_thu_tu_dong() -> None:
    kq = _theo([_p("c", 9), _p("a", 1), _p("b", 5)])
    # Ngày có ≥ 2 lần (bấm "Kiểm kê cuối ngày"): lần 1 = đầu ngày, chốt sau cùng = ★.
    assert kq == {"a": ("a", 1, DAU), "b": ("b", 2, None), "c": ("c", 3, SAO)}


def test_ban_sua_thuoc_lan_goc_khong_doi_thu_tu() -> None:
    # Bản sửa chốt muộn hơn lần 2 vẫn là lần 1; bản sửa 3 nối qua bản sửa 2.
    kq = _theo(
        [_p("a", 1), _p("b", 5), _p("a2", 8, truoc="a"), _p("a3", 9, truoc="a2")]
    )
    assert kq["a2"] == ("a", 1, DAU)
    assert kq["a3"] == ("a", 1, DAU)
    assert kq["b"] == ("b", 2, SAO)


def test_lan_dang_dem_co_so_ke_tiep_phieu_ca_cu_do_dang_bi_bo() -> None:
    kq = _theo(
        [_p("n", None), _p("d", 1, loai="DAU"), _p("c", None, loai="CUOI"), _p("a", 2)]
    )
    assert kq["n"] == ("n", 2, DANG_DEM)  # "Lần 2 · Đang đếm", không chữ "nháp"
    assert kq["d"] == ("d", None, None)  # phiếu ca cũ đã chốt: giữ để xem
    assert "c" not in kq  # phiếu ca cũ còn dở: không mở tiếp được → không hiện
    assert kq["a"] == ("a", 1, SAO)
    assert _theo([_p("m", None)])["m"] == ("m", 1, DANG_DEM)


def test_moi_ngay_dem_rieng() -> None:
    kq = _theo([_p("a", 1), _p("b", 2, ngay=date(2026, 12, 7))])
    assert kq["a"][1:] == (1, SAO)
    assert kq["b"][1:] == (1, SAO)


def test_goc_ngoai_danh_sach_van_gom_dung() -> None:
    # Danh sách cắt 60 dòng: bản sửa còn, gốc đã rơi ra ngoài.
    assert _theo([_p("x2", 4, truoc="x")])["x2"] == ("x", None, None)


def test_dung_lai_chi_lan_hom_nay_khong_phai_sao() -> None:
    rows = [
        _p("a", 1),
        _p("b", 5),
        _p("a2", 8, truoc="a"),
        _p("n", None),
        _p("c", 2, ngay=date(2026, 12, 7)),
        _p("d", 3, ngay=date(2026, 12, 7)),
    ]
    kq = {r["id"]: (r["la_cuoi_ngay"], r["dung_lai_duoc"]) for r in xep_lan(rows, D)}
    assert kq == {
        "a": (False, True),
        "b": (True, False),  # ★ rồi
        "a2": (False, False),  # bản sửa: dùng lại theo lần gốc
        "n": (False, False),
        "c": (False, False),  # ngày cũ chỉ xem
        "d": (True, False),
    }
    assert not any(r["dung_lai_duoc"] for r in xep_lan(rows))  # thiếu hôm nay
