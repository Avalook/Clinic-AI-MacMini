"""Khuôn của danh mục quyền: mức rủi ro, phạm vi, khối, quyền, lego (màn).

Tách khỏi `catalogue.py` (tệp ấy đã quá trần kích thước, chỉ được giảm) để phần
quyền của từng khối nghiệp vụ khai ở tệp riêng mà không vòng import —
`catalogue.py` nạp lại mọi tên ở đây.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum


class MucRuiRo(str, Enum):
    """Nặng nhẹ của một quyền — dùng để cảnh báo trên màn quản lý."""

    VAN_HANH = "operational"
    TIEN = "financial"
    LAM_SANG = "clinical"
    QUAN_TRI = "admin"


class PhamVi(str, Enum):
    """Quyền có hiệu lực tới đâu (#132: scope tối thiểu)."""

    PHONG_KHAM = "CLINIC"
    PHONG = "ROOM"
    CA = "SHIFT"


@dataclass(frozen=True)
class KhoiCongViec:
    """Một khối bật/tắt trên màn quản lý."""

    ma: str
    ten: str
    module: str
    mo_ta: str


@dataclass(frozen=True)
class Quyen:
    """Một capability — đơn vị mà LỆNH hỏi tới."""

    ma: str
    ten: str
    khoi: str
    module: str
    rui_ro: MucRuiRo
    chung_chi_lam_sang: bool = False
    # Sequence + default_factory: tuple một phần tử phải viết kèm dấu phẩy
    # cuối, và bài kiểm cú pháp SQL quét mọi dòng Python sẽ báo nhầm.
    pham_vi_ho_tro: Sequence[PhamVi] = field(
        default_factory=lambda: [PhamVi.PHONG_KHAM]
    )


@dataclass(frozen=True)
class Man:
    """Một LEGO = một node thanh bên (Tuyền 25/09/2026). Bật lego = có đủ mọi
    khối của nó; một khối có thể nằm trong nhiều lego (Ghi bệnh án ở Tư vấn, Bàn
    khám, Phòng dịch vụ)."""

    ma: str
    ten: str
    duong: str
    khoi: Sequence[str]
    mac_dinh_cho: str
    #: Mọi màn (đường dẫn thanh bên) thuộc lego này.
    cac_duong: Sequence[str] = field(default_factory=list)
    #: Lego to / lego nhỏ: bật rồi chọn PHÒNG (phạm vi ROOM của khối này).
    khoi_theo_phong: str | None = None


def lego(
    ma: str,
    ten: str,
    cac_duong: Sequence[str],
    khoi: Sequence[str],
    mac_dinh_cho: str,
    khoi_theo_phong: str | None = None,
) -> Man:
    return Man(ma, ten, cac_duong[0], khoi, mac_dinh_cho, cac_duong, khoi_theo_phong)


__all__ = ["KhoiCongViec", "Man", "MucRuiRo", "PhamVi", "Quyen", "lego"]
