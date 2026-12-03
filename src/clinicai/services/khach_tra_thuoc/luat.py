"""Hàm thuần của khách trả thuốc — test không cần DB."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

NOI_VE = {"QUAY": "quầy", "KHO": "kho"}


def doc_so_tra(v: Any) -> Decimal | None:
    """Số người gõ ở ô Trả → Decimal > 0; rác / rỗng / âm / 0 → None (không ném)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    # Trần 1 triệu: "1e999" là số hữu hạn nhưng là rác gõ nhầm, không phải số trả.
    if not d.is_finite() or d <= 0 or d > 1_000_000:
        return None
    return d


def so_gon(d: Decimal) -> str:
    """10.000 → "10"; 2.500 → "2,5" (kiểu Việt)."""
    s = f"{d.normalize():f}"
    return s.replace(".", ",")


def ly_do_tra(
    *,
    khach: str,
    thuoc: str,
    so_luong: Decimal,
    don_vi: str | None,
    lo: str,
    noi_ve: str | None,
    ngay: date,
) -> str:
    """Khuôn Tuyền chốt 03/12: "Khách A hoàn trả thuốc B 10 viên thuộc lô C, nhập lại
    lô C tại quầy ngày 3/12." Cơ sở chưa tách kho / quầy thì không nói nơi."""
    tai = f" tại {NOI_VE[noi_ve]}" if noi_ve in NOI_VE else ""
    dv = f" {don_vi}" if don_vi else ""
    return (
        f"Khách {khach} hoàn trả thuốc {thuoc} {so_gon(so_luong)}{dv} thuộc lô {lo}, "
        f"nhập lại lô {lo}{tai} ngày {ngay.day}/{ngay.month}."
    )


def ten_thuoc(name_base: str | None, name_raw: str | None, variant: str | None) -> str:
    ten = name_base or name_raw or "—"
    return f"{ten} ({variant})" if variant else ten
