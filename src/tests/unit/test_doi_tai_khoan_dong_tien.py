"""Đổi tài khoản nhận (1c): dòng tiền giữ tài khoản LÚC thu, ngày đổi có cặp ra/vào.

Trước 1c, ``tai_khoan_nhan_id`` bị ghi đè nên mở lại ngày thu thấy tiền nằm ở tài
khoản mới. Hàm thuần, ``lan`` dựng như hàng SQL (cột ``doi_tk`` = sổ đổi tài khoản).
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

from clinicai.services.tai_chinh.doc.dong_tien import su_viec_cua_lan_thu
from tests.unit.test_dong_tien_mot_luat import D1, NGAY, _lan

D2 = D1 + NGAY


def _ck(**kw: Any) -> dict[str, Any]:
    """CK 1000 thu lúc D1; tài khoản HIỆN TẠI tk2 (đã đổi)."""
    doi_tk = kw.pop("doi_tk", [])
    lan = _lan(**{"method": "TRANSFER", "tai_khoan_id": "tk2", **kw})
    lan["doi_tk"] = json.dumps(doi_tk, default=str)
    return lan


def _theo_tk(lan: dict[str, Any], i: int) -> dict[tuple[str | None, Any], int]:
    o: dict[tuple[str | None, Any], int] = {}
    for s in su_viec_cua_lan_thu(
        lan,
        D1 + i * NGAY - timedelta(hours=3),
        D1 + (i + 1) * NGAY - timedelta(hours=3),
    ):
        k = (s.hinh_thuc, s.tai_khoan_id)
        o[k] = o.get(k, 0) + s.so_tien
    return {k: v for k, v in o.items() if v}


def test_doi_tai_khoan_hom_sau_ngay_thu_giu_tai_khoan_cu() -> None:
    lan = _ck(doi_tk=[{"luc": D2, "cu": "tk1", "moi": "tk2"}])
    assert _theo_tk(lan, 0) == {("TRANSFER", "tk1"): 1000}
    assert _theo_tk(lan, 1) == {("TRANSFER", "tk1"): -1000, ("TRANSFER", "tk2"): 1000}
    ds = su_viec_cua_lan_thu(lan, D1 - NGAY, D2 + NGAY)
    assert sum(s.so_tien for s in ds) == 1000
    assert {s.loai for s in ds if s.luc == D2} == {"DOI_TAI_KHOAN"}


def test_hai_lan_doi_moi_lan_tu_tai_khoan_truoc_do() -> None:
    lan = _ck(
        tai_khoan_id="tk3",
        doi_tk=[
            {"luc": D2, "cu": "tk1", "moi": "tk2"},
            {"luc": D2 + NGAY, "cu": "tk2", "moi": "tk3"},
        ],
    )
    assert _theo_tk(lan, 0) == {("TRANSFER", "tk1"): 1000}
    assert _theo_tk(lan, 2) == {("TRANSFER", "tk2"): -1000, ("TRANSFER", "tk3"): 1000}


def test_doi_sang_ck_kem_chon_tai_khoan_cung_luc_khong_tru_tai_khoan_cu() -> None:
    """Đổi hình thức TM → CK và gắn tài khoản trong CÙNG giao dịch (cùng giờ): chỉ
    một lần dời TM → CK vào tk2; không có dòng −1000 cho tài khoản "chưa gắn"."""
    luc = D2 + timedelta(hours=1)
    lan = _lan(
        method="CASH",
        tai_khoan_id="tk2",
        doi=[{"luc": luc, "method_moi": "TRANSFER", "boi": "nv"}],
    )
    lan["doi_tk"] = json.dumps([{"luc": luc, "cu": None, "moi": "tk2"}], default=str)
    assert _theo_tk(lan, 0) == {("CASH", None): 1000}
    assert _theo_tk(lan, 1) == {("CASH", None): -1000, ("TRANSFER", "tk2"): 1000}


def test_doi_khi_ck_con_cho_khong_la_tien_doi() -> None:
    """Đổi tài khoản lúc CK còn chờ (trước giờ tiền về): tiền về thẳng tài khoản mới."""
    lan = _ck(doi_tk=[{"luc": D1 - timedelta(hours=1), "cu": "tk1", "moi": "tk2"}])
    assert _theo_tk(lan, 0) == {("TRANSFER", "tk2"): 1000}


def test_huy_sau_khi_doi_tru_tai_khoan_moi() -> None:
    lan = _ck(
        status="VOIDED",
        closed_at=D2 + NGAY,
        nguoi_huy="ql",
        doi_tk=[{"luc": D2, "cu": "tk1", "moi": "tk2"}],
    )
    assert _theo_tk(lan, 2) == {("TRANSFER", "tk2"): -1000}
    ds = su_viec_cua_lan_thu(lan, D1 - NGAY, D2 + 2 * NGAY)
    assert sum(s.so_tien for s in ds) == 0


def test_khong_co_so_doi_dung_tai_khoan_hien_tai() -> None:
    assert _theo_tk(_ck(), 0) == {("TRANSFER", "tk2"): 1000}
    lan = _lan(method="TRANSFER", tai_khoan_id="tk2")  # hàng cũ không có cột doi_tk
    assert _theo_tk(lan, 0) == {("TRANSFER", "tk2"): 1000}
