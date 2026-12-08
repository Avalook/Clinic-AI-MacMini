"""Chi tiết lần thu tiền thuốc ĐÃ THU cho Cấp thuốc (Tuyền 03/12/2026: chữ "Đã thu"
quá bé, không thấy số tiền) — màn chỉ vẽ "Đã thu 360.000đ · Tiền mặt · 13:55"."""

from __future__ import annotations

from typing import Any

from clinicai.services.phan_thu import doc_phan_db


def chi_tiet_da_thu(lan: Any) -> dict[str, Any] | None:
    """`lan` = dòng lần thu (amount, created_at, phan, method); None khi chưa thu."""
    if lan is None:
        return None
    return {
        "so_tien": int(lan["amount"]),
        "luc": lan["created_at"].isoformat(),
        "phan": doc_phan_db(lan["phan"]),
        "phuong_thuc": lan["method"],
    }
