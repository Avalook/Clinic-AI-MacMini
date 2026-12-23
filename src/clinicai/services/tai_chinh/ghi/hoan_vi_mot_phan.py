"""Hoàn MỘT PHẦN tiền ví (22/12/2026): ví 900k, khách chỉ lấy lại 400k; hoặc đã dùng
một phần trả lượt khác, khách xin nốt phần còn lại.

Không có đường hoàn riêng: vẫn là phiếu hoàn tiền thừa của lượt, chỉ cắt danh sách
dòng cho đủ số tiền. Phiếu hoàn ghi theo SỐ LƯỢNG của dòng (``payment_refund_line``),
nên phần hoàn dở một dòng đổi tiền ra số lượng theo tỉ lệ. Thuần, không chạm DB.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from clinicai.api.exceptions import ConflictError, ValidationError

#: Đủ nhỏ để đổi ngược ra đúng từng đồng với dòng dưới một tỉ.
_LE = Decimal("0.000000000001")


def doc_so_tien_hoan(raw: object) -> int | None:
    """Số tiền khách lấy lại; ``None`` = lấy hết. Rác / ≤ 0 → 422."""
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValidationError("Số tiền hoàn không hợp lệ.")
    if not (0 < raw < 10**11) or raw != int(raw):
        raise ValidationError("Số tiền hoàn phải là số đồng lớn hơn 0.")
    return int(raw)


def cat_theo_so_tien(
    dong: Sequence[dict[str, Any]], so_tien: int | None, da_thay: int | None = None
) -> list[dict[str, Any]]:
    """Các dòng tiền thừa còn hoàn được, cắt cho tổng đúng ``so_tien`` (None = hết).

    ``da_thay``: tiền thừa của lượt người bấm đang nhìn thấy. Khác số lúc này (người
    khác vừa hoàn, bấm hai lần) → 409, không hoàn thêm lần nữa. Tiền của dịch vụ bỏ
    lấy trước, tiền khách tự gửi ví lấy sau: khối "Tiền thừa" ở quầy ghi dịch vụ nào
    thì hoàn của dịch vụ ấy."""
    con = [dict(d) for d in dong if d["con_sl"] > 0 and d["so_tien"] > 0]
    con.sort(key=lambda d: d.get("loai") == "GUI_VI")
    tong = sum(int(d["so_tien"]) for d in con)
    if da_thay is not None and da_thay != tong:
        raise ConflictError(
            "Số tiền thừa của lượt vừa thay đổi — tải lại rồi hoàn theo số mới."
        )
    if so_tien is None or not con:
        return con
    if so_tien > tong:
        cau = f"{tong:,}".replace(",", ".")
        raise ConflictError(f"Lượt này chỉ còn {cau}đ để hoàn.")
    ra: list[dict[str, Any]] = []
    thieu = so_tien
    for d in con:
        if thieu <= 0:
            break
        lay = min(thieu, int(d["so_tien"]))
        if lay < int(d["so_tien"]):
            d["con_sl"] = (Decimal(lay) * d["sl_moi_dong"]).quantize(_LE)
        d["so_tien"] = lay
        ra.append(d)
        thieu -= lay
    return ra


__all__ = ["cat_theo_so_tien", "doc_so_tien_hoan"]
