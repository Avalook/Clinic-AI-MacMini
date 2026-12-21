"""Quyền của khối tài chính (kế hoạch tài chính mục 4.6, M14 — Tuyền chốt 21/12).

Quản lý xử lý nợ và ví của khách: xoá nợ, khôi phục nợ, hoàn tiền ví, đặt số ngày
nhắc nợ. Khối riêng (không gộp vào `ke_toan`) vì nhóm mẫu Kế toán có `ke_toan` mà
M14 giao việc này cho Quản lý; Quản lý cấp thêm cho ai tuỳ ý ở màn Phân quyền.
`catalogue.py` nối ba bộ dưới vào KHOI / QUYEN / MAN.
"""

from __future__ import annotations

from clinicai.permissions.khuon import KhoiCongViec, Man, MucRuiRo, Quyen, lego

XU_LY_NO_VI = "xu_ly_no_vi"

KHOI_TAI_CHINH: tuple[KhoiCongViec, ...] = (
    KhoiCongViec(
        XU_LY_NO_VI,
        "Nợ và ví khách",
        "accounting",
        "Xoá / khôi phục nợ, hoàn tiền ví, đặt số ngày nhắc nợ — mặc định Quản lý",
    ),
)

QUYEN_TAI_CHINH: tuple[Quyen, ...] = (
    Quyen(
        "accounting.debt.manage",
        "Xử lý nợ và ví của khách (xoá / khôi phục nợ, hoàn ví, số ngày nhắc)",
        XU_LY_NO_VI,
        "accounting",
        MucRuiRo.TIEN,
    ),
)

#: Mã lego viết chữ thẳng: test ranh giới giao diện (`cua-quyen-lego-boundary`) đọc
#: tệp này bằng chữ để so ba nơi lego / thanh bên / cửa trang.
MAN_TAI_CHINH: tuple[Man, ...] = (
    lego("xu_ly_no_vi", "Nợ và ví khách", ["/no-va-vi"], [XU_LY_NO_VI], "Quản lý"),
)

__all__ = ["KHOI_TAI_CHINH", "MAN_TAI_CHINH", "QUYEN_TAI_CHINH", "XU_LY_NO_VI"]
