"""Một phiếu thu đã nhận THẬT bao nhiêu tiền — cho màn liệt kê từng phiếu.

Lần trả trộn: tiền mặt vào két ngay lúc lập phiếu, chuyển khoản về sau. Trong lúc chờ,
phiếu mới nhận phần tiền mặt; bị huỷ lúc chờ thì phần tiền mặt ấy phải trả lại khách.
Ô tổng của màn không tính ở đây mà cộng từ ``su_viec_tien``; hàm này chỉ để số trên
từng dòng khớp với ô tổng.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from clinicai.services.phan_thu import TIEN_MAT

CHO_TIEN_VE = "PENDING_VERIFICATION"
HUY_LUC_CHO = "CANCELLED"

Phan = Sequence[Mapping[str, Any]]


def tien_da_nhan(lan: Mapping[str, Any], phan: Phan) -> int:
    """Tiền thật đã nhận của lần thu: cả phiếu, hoặc chỉ phần tiền mặt khi chuyển
    khoản chưa về (kể cả đã huỷ lúc chờ). Thuần."""
    if lan.get("status") not in (CHO_TIEN_VE, HUY_LUC_CHO):
        return int(lan.get("amount") or 0)
    return sum(int(p["so_tien"]) for p in phan if p["hinh_thuc"] == TIEN_MAT)


def tien_cho_ve(lan: Mapping[str, Any], phan: Phan) -> int:
    """Phần chuyển khoản còn chờ về; 0 khi không chờ. Thuần."""
    if lan.get("status") != CHO_TIEN_VE:
        return 0
    return int(lan.get("amount") or 0) - tien_da_nhan(lan, phan)


def phan_da_nhan(lan: Mapping[str, Any], phan: Phan) -> list[dict[str, Any]]:
    """Các phần để ghi nhãn hình thức: huỷ lúc chờ thì chỉ còn tiền mặt. Thuần."""
    huy = lan.get("status") == HUY_LUC_CHO
    return [dict(p) for p in phan if not huy or p["hinh_thuc"] == TIEN_MAT]


__all__ = ["CHO_TIEN_VE", "HUY_LUC_CHO", "phan_da_nhan", "tien_cho_ve", "tien_da_nhan"]
