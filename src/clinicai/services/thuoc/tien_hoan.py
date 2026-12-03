"""Tiền trả lại cho một phần số lượng của dòng hoá đơn đã thu — MỘT luật cho hoàn tiền
ở thu ngân (`hoan_tien_service`) và khách trả thuốc (`khach_tra_thuoc.tien`)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


def tien_hoan_theo_so_luong(
    sl: Decimal,
    *,
    so_luong_tong: Decimal,
    con_sl: Decimal,
    con_tien: int,
    don_gia: Decimal,
    line_total: int,
    giam: int,
) -> int:
    """Lấy nốt số lượng cuối thì lấy hết tiền còn lại (không dư vài đồng do làm tròn:
    dòng có giảm giá, bán hộp trả lẻ gói). Dòng có giảm giá: ``line_total`` đã là số
    SAU giảm = số thật đã thu → chia theo tỉ lệ số lượng."""
    if sl >= con_sl:
        return con_tien
    if giam == 0:
        return int((sl * Decimal(don_gia)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    if so_luong_tong <= 0:
        return 0
    return min(
        con_tien,
        int(
            (sl * Decimal(line_total) / so_luong_tong).quantize(
                Decimal(1), rounding=ROUND_HALF_UP
            )
        ),
    )
