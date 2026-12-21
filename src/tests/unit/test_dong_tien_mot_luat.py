"""Luật dòng tiền của MỘT lần thu (``tai_chinh/doc/dong_tien.su_viec_cua_lan_thu``).

Hàm thuần: dựng ``lan`` như hàng SQL trả về, kiểm khoản tiền rơi vào từng ngày.
Ngày D1, D2, D3 liền nhau; mỗi ca kiểm cả "cộng mọi ngày = số cuối" và
"ngày cũ không đổi khi có việc hôm sau".
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from clinicai.services.tai_chinh.doc.dong_tien import su_viec_cua_lan_thu

D1 = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
NGAY = timedelta(days=1)


def _lan(**kw: Any) -> dict[str, Any]:
    lan: dict[str, Any] = {
        "id": "c1",
        "visit_id": "v1",
        "kind": "thuoc",
        "status": "PAID",
        "amount": 1000,
        "method": "CASH",
        "paid_at": D1,
        "closed_at": None,
        "tai_khoan_id": "tk1",
        "nguoi_thu": "thu_ngan",
        "nguoi_huy": None,
        "phan": "[]",
        "doi": "[]",
        "da_hoan": 0,
        "da_hoan_tm": 0,
    }
    lan.update(kw)
    for k in ("phan", "doi"):
        if not isinstance(lan[k], str):
            lan[k] = json.dumps(lan[k], default=str)
    return lan


def _ngay(lan: dict[str, Any], i: int) -> dict[str | None, int]:
    """Tiền theo hình thức của ngày thứ ``i`` (0 = D1)."""
    o: dict[str | None, int] = {}
    for s in su_viec_cua_lan_thu(
        lan,
        D1 + i * NGAY - timedelta(hours=3),
        D1 + (i + 1) * NGAY - timedelta(hours=3),
    ):
        o[s.hinh_thuc] = o.get(s.hinh_thuc, 0) + s.so_tien
    return {k: v for k, v in o.items() if v}


def test_thu_tien_mat_mot_ngay() -> None:
    assert _ngay(_lan(), 0) == {"CASH": 1000}
    assert _ngay(_lan(), 1) == {}


def test_tra_bang_vi_khong_phai_tien_that_ke_ca_khi_huy() -> None:
    # Tiền ví đã vào két ở lần thu gốc (3c): lần thu VI và việc huỷ nó không sinh khoản.
    assert _ngay(_lan(method="VI"), 0) == {}
    huy = _lan(method="VI", status="VOIDED", closed_at=D1 + NGAY)
    assert _ngay(huy, 0) == {} and _ngay(huy, 1) == {}


def test_doi_hinh_thuc_hom_sau_khong_doi_so_ngay_thu() -> None:
    lan = _lan(doi=[{"luc": D1 + NGAY, "method_moi": "TRANSFER", "boi": "ql"}])
    assert _ngay(lan, 0) == {"CASH": 1000}, "ngày thu giữ hình thức lúc thu"
    assert _ngay(lan, 1) == {"CASH": -1000, "TRANSFER": 1000}
    dong = su_viec_cua_lan_thu(lan, D1 + NGAY, D1 + 2 * NGAY)
    assert {s.loai for s in dong} == {"DOI_HINH_THUC"}
    assert {s.boi for s in dong} == {"ql"}
    assert next(s.tai_khoan_id for s in dong if s.hinh_thuc == "TRANSFER") == "tk1"


def test_doi_sang_chia_hai_hinh_thuc() -> None:
    lan = _lan(
        doi=[
            {
                "luc": D1 + NGAY,
                "method_moi": "TRANSFER",
                "tien_mat": 300,
                "chuyen_khoan": 700,
            }
        ]
    )
    assert _ngay(lan, 1) == {"CASH": -700, "TRANSFER": 700}


def test_doi_hai_lan_moi_lan_tinh_tu_ban_ngay_truoc() -> None:
    lan = _lan(
        doi=[
            {"luc": D1 + NGAY, "method_moi": "TRANSFER"},
            {"luc": D1 + 2 * NGAY, "method_moi": "CASH"},
        ]
    )
    assert _ngay(lan, 1) == {"CASH": -1000, "TRANSFER": 1000}
    assert _ngay(lan, 2) == {"CASH": 1000, "TRANSFER": -1000}


def test_phan_luc_thu_nhieu_hinh_thuc() -> None:
    lan = _lan(
        phan=[
            {"hinh_thuc": "CASH", "so_tien": 400},
            {"hinh_thuc": "TRANSFER", "so_tien": 600},
        ]
    )
    assert _ngay(lan, 0) == {"CASH": 400, "TRANSFER": 600}


def test_doi_truoc_khi_tien_ve_khong_la_tien_doi() -> None:
    """CK chờ đổi sang tiền mặt rồi mới thu: ngày thu ghi tiền mặt, không có dòng
    "− chuyển khoản" vì chuyển khoản chưa từng về."""
    lan = _lan(
        method="TRANSFER",
        paid_at=D1 + NGAY,
        doi=[{"luc": D1 + timedelta(hours=1), "method_moi": "CASH"}],
    )
    assert _ngay(lan, 0) == {}
    assert _ngay(lan, 1) == {"CASH": 1000}


def test_huy_hom_sau_tru_ngay_huy() -> None:
    lan = _lan(status="VOIDED", closed_at=D1 + NGAY, nguoi_huy="ql")
    assert _ngay(lan, 0) == {"CASH": 1000}
    assert _ngay(lan, 1) == {"CASH": -1000}


def test_huy_cung_ngay_ra_khong() -> None:
    lan = _lan(status="VOIDED", closed_at=D1 + timedelta(hours=2))
    assert _ngay(lan, 0) == {}


def test_hoan_mot_phan_roi_huy_khong_tru_hai_lan() -> None:
    """Thu 1.000 TM, hoàn 300 TM (dòng HOAN riêng, ngày hoàn), rồi huỷ: két chỉ
    giảm thêm 700 ở ngày huỷ — cộng ba ngày về 0, không âm 300."""
    lan = _lan(status="VOIDED", closed_at=D1 + 2 * NGAY, da_hoan=300, da_hoan_tm=300)
    assert _ngay(lan, 2) == {"CASH": -700}


def test_huy_sau_khi_doi_tru_theo_hinh_thuc_moi() -> None:
    lan = _lan(
        status="VOIDED",
        closed_at=D1 + 2 * NGAY,
        doi=[{"luc": D1 + NGAY, "method_moi": "TRANSFER"}],
    )
    tong = [_ngay(lan, i) for i in range(3)]
    assert tong[2] == {"TRANSFER": -1000}
    cong: dict[str | None, int] = {}
    for o in tong:
        for k, v in o.items():
            cong[k] = cong.get(k, 0) + v
    assert {k: v for k, v in cong.items() if v} == {}


def test_doi_dung_gio_huy_tong_van_ve_khong() -> None:
    """Lần đổi trùng giây với giờ huỷ: dòng đổi và dòng huỷ cùng dùng bản mới."""
    lan = _lan(
        status="VOIDED",
        closed_at=D1 + NGAY,
        doi=[{"luc": D1 + NGAY, "method_moi": "TRANSFER"}],
    )
    assert _ngay(lan, 0) == {"CASH": 1000}
    assert _ngay(lan, 1) == {"CASH": -1000}


def test_doi_sau_gio_huy_khong_la_tien() -> None:
    lan = _lan(
        status="VOIDED",
        closed_at=D1 + NGAY,
        doi=[{"luc": D1 + 2 * NGAY, "method_moi": "TRANSFER"}],
    )
    assert _ngay(lan, 2) == {}


def test_hoan_ck_tren_phieu_tien_mat_roi_huy() -> None:
    """Hoàn 300 bằng CK (đi tài khoản, dòng HOAN riêng) rồi huỷ: huỷ trừ 700
    tiền mặt — phần đã hoàn trừ vào phần thu còn lại, không trừ hai lần."""
    lan = _lan(status="VOIDED", closed_at=D1 + 2 * NGAY, da_hoan=300, da_hoan_tm=0)
    assert _ngay(lan, 2) == {"CASH": -700}


def test_giam_het_khong_co_dong_tien() -> None:
    assert _ngay(_lan(amount=0), 0) == {}


def test_qr_cu_doc_ra_chuyen_khoan() -> None:
    assert _ngay(_lan(method="QR"), 0) == {"TRANSFER": 1000}
