"""Khối SỔ DOANH THU nghe sự kiện làm đổi giá trị ghi nhận (kế hoạch tài chính chặng 2).

Làm xong / hoàn tác làm xong / bỏ / khôi phục / mang sang chỉ định, khám xong / mở
lại khám (M1), thu / huỷ phiếu / hoàn tiền, khách trả thuốc → tính lại giá trị mọi
nguồn của các lượt bị chạm rồi ghi phần chênh (`services/tai_chinh/so_doanh_thu.py`),
đúng ngày của từng việc dù worker trễ (`events/chup_so.py`).

Lượt bị chạm = lượt của sự kiện + lượt cũ của chỉ định mang sang + các lượt mà tiền
của lần thu / lần hoàn chạm tới (cùng hàm sổ nợ dùng) + các lượt của phiếu trả thuốc.
Phát lại lịch sử thì im: giá trị đọc bây giờ không phải giá trị lúc ấy.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import asyncpg

from clinicai.events.catalogue import SO_DOANH_THU
from clinicai.events.chup_so import ghi_dung_luc
from clinicai.events.consumers.so_no import luot_lien_quan
from clinicai.events.worker import SuKienDaNhan, dang_ky


async def cac_luot(
    conn: asyncpg.Connection, clinic_id: str, chu: Mapping[str, Any]
) -> list[str]:
    """Các lượt mà sự kiện có payload ``chu`` chạm tới."""
    luot = {str(chu[k]) for k in ("visit_id", "tu_visit_id") if chu.get(k)}
    luot.update(str(v) for v in chu.get("visit_ids") or ())
    luot.update(await luot_lien_quan(conn, clinic_id, chu))
    return sorted(luot)


async def ghi_so_doanh_thu(conn: asyncpg.Connection, su_kien: SuKienDaNhan) -> None:
    await ghi_dung_luc(conn, su_kien, SO_DOANH_THU)


dang_ky(SO_DOANH_THU, ghi_so_doanh_thu)

__all__ = ["cac_luot", "ghi_so_doanh_thu"]
