"""Dòng tiền mẫu cho test thuần của màn Hoá đơn (1b-D).

Từ 1b-D mọi ô tiền thật của màn đọc ``su_viec_tien``. Test thuần chỉ có phiếu mẫu với
cờ ``trong_ky`` / ``huy_trong_ky`` — module này đặt giờ theo đúng cờ rồi gọi HÀM THẬT
``su_viec_cua_lan_thu`` (không tự cộng tiền), nên test vẫn đo luật của dòng tiền.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from typing import Any

from clinicai.core.clock import CLINIC_TZ
from clinicai.services.hoa_don_projection import gom_hoa_don
from clinicai.services.phan_thu import chuan_hinh_thuc
from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien, su_viec_cua_lan_thu

TU = datetime(2026, 10, 13, tzinfo=CLINIC_TZ)
DEN = TU + timedelta(days=1)
_TRONG = TU + timedelta(hours=9)
_TRUOC = TU - timedelta(days=1)


def _lan(r: Mapping[str, Any], hoan: list[Mapping[str, Any]]) -> dict[str, Any]:
    xong = [h for h in hoan if h.get("status") == "COMPLETED"]
    huy_trong = bool(r.get("huy_trong_ky"))
    return {
        "id": r["id"],
        "visit_id": r.get("visit_id"),
        "kind": r.get("kind") or "dich_vu",
        "status": r.get("status") or "PAID",
        "amount": r["amount"],
        "method": r.get("method"),
        "phan": r.get("phan"),
        "doi": [],
        "paid_at": _TRONG if r.get("trong_ky") else _TRUOC,
        # Huỷ trong kỳ: sau mọi khoản hoàn mẫu; huỷ ngoài kỳ mà thu trong kỳ: sau kỳ.
        "closed_at": _TRONG + timedelta(hours=3)
        if huy_trong
        else (DEN + timedelta(hours=1) if r.get("trong_ky") else _TRUOC),
        "tai_khoan_id": r.get("tai_khoan_id"),
        "nguoi_thu": None,
        "nguoi_huy": None,
        "da_hoan": sum(int(h["amount"]) for h in xong),
        "da_hoan_tm": sum(
            int(h["amount"]) for h in xong if chuan_hinh_thuc(h.get("method")) == "CASH"
        ),
    }


def dong_tien_mau(
    rows: Iterable[Mapping[str, Any]], refunds: Iterable[Mapping[str, Any]] = ()
) -> list[SuViecTien]:
    """``su_viec_tien`` của kỳ mẫu ``[TU, DEN)`` từ phiếu + khoản hoàn mẫu."""
    hoan = list(refunds)
    ds: list[SuViecTien] = []
    for r in rows:
        if (r.get("status") or "PAID") not in ("PAID", "VOIDED"):
            continue  # lần chờ chuyển khoản đã huỷ: chưa từng thu
        cua = [h for h in hoan if h.get("cycle_id") == r["id"]]
        ds += su_viec_cua_lan_thu(_lan(r, cua), TU, DEN)
    for h in hoan:
        if h.get("status") == "COMPLETED" and h.get("trong_ky"):
            ht = chuan_hinh_thuc(h.get("method"))
            ds.append(
                SuViecTien(
                    "HOAN",
                    _TRONG + timedelta(hours=1),
                    -int(h["amount"]),
                    ht,
                    h.get("tai_khoan_id") if ht == "TRANSFER" else None,
                    str(h["cycle_id"]),
                    str(h.get("id")),
                    None,
                    "dich_vu",
                    None,
                )
            )
    return ds


def gom_hoa_don_mau(
    receipts: list[dict[str, Any]], refunds: list[dict[str, Any]], *a: Any, **kw: Any
) -> dict[str, Any]:
    """``gom_hoa_don`` như máy chủ gọi: ô tiền đọc dòng tiền của kỳ — dựng từ
    phiếu mẫu khi test không truyền ``dong_tien``."""
    kw.setdefault("dong_tien", dong_tien_mau(receipts, refunds))
    return gom_hoa_don(receipts, refunds, *a, **kw)
