"""Khối "Sau khi thu" của một hoá đơn: những gì làm tiền của phiếu thay đổi. Thuần."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from clinicai.core.clock import iso
from clinicai.services.phan_thu import TEN_HINH_THUC, doc_phan_db
from clinicai.services.tai_chinh.doc.tien_da_nhan import tien_da_nhan


def _huy_phieu(row: Mapping[str, Any]) -> dict[str, Any]:
    dong, thu = row.get("closed_at"), row.get("paid_at")
    co_gio = isinstance(dong, datetime) and isinstance(thu, datetime)
    return {
        "luc": iso(dong),
        "loai": "HUY_PHIEU",
        "nguoi": row.get("nguoi_huy"),
        "mo_ta": "",
        "ly_do": row.get("close_reason"),
        "so_tien": -int(row["amount"]),
        "sau_giay": int((row["closed_at"] - row["paid_at"]).total_seconds())
        if co_gio
        else None,
    }


def _huy_cho_ck(row: Mapping[str, Any]) -> dict[str, Any]:
    """Huỷ lúc chờ chuyển khoản; trả trộn thì phần tiền mặt đã nhận phải trả lại."""
    tien_mat = tien_da_nhan(row, doc_phan_db(row.get("phan")))
    return {
        "luc": iso(row.get("closed_at")),
        "loai": "HUY_CHO_CK",
        "nguoi": row.get("nguoi_huy"),
        "mo_ta": "Trả lại khách phần tiền mặt đã nhận"
        if tien_mat
        else "Huỷ lần chờ chuyển khoản — chưa ghi thu",
        "ly_do": row.get("close_reason"),
        "so_tien": -tien_mat,
    }


def su_kien_cua_phieu(
    row: Mapping[str, Any],
    refunds: Sequence[Mapping[str, Any]],
    lines: Sequence[Mapping[str, Any]],
    doi_ht: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Những gì làm tiền của phiếu thay đổi SAU khi bấm thu, theo giờ. Thuần."""

    def ten(ma: object) -> str:
        return TEN_HINH_THUC.get(str(ma or ""), "Không rõ")

    ev: list[dict[str, Any]] = [
        {
            "luc": iso(d.get("luc")),
            "loai": "DOI_HINH_THUC",
            "nguoi": d.get("nguoi"),
            "mo_ta": f"{ten(d.get('method_cu'))} → {ten(d.get('method_moi'))}",
            "ly_do": d.get("ly_do"),
            "so_tien": int(row["amount"]),
        }
        for d in doi_ht
    ]
    ev += [
        {
            "luc": iso(d.get("bo_luc")),
            "loai": "BO_DICH_VU",
            "nguoi": None,
            "mo_ta": str(d.get("ten") or ""),
            "ly_do": None,
            "so_tien": int(d.get("thanh_tien") or 0),
        }
        for d in lines
        if d.get("da_bo")
    ]
    ev += [
        {
            "luc": r["hoan_luc"] or r["huy_luc"] or r["lap_luc"],
            "loai": "HOAN_TIEN",
            "nguoi": r["nguoi_hoan"] or r["nguoi_lap"],
            "mo_ta": TEN_HINH_THUC.get(str(r.get("hinh_thuc") or ""), ""),
            "ly_do": r["ly_do"],
            "so_tien": -int(r["so_tien"]),
            "trang_thai": r["trang_thai"],
        }
        for r in refunds
    ]
    if row.get("status") == "VOIDED":
        ev.append(_huy_phieu(row))
    if row.get("status") == "CANCELLED":
        ev.append(_huy_cho_ck(row))
    return sorted(ev, key=lambda e: e["luc"] or "9999")


__all__ = ["su_kien_cua_phieu"]
