"""Khối SỔ NGHĨA VỤ nghe sự kiện làm đổi ví / nhận trước / chờ hoàn / khách nợ
(kế hoạch tài chính chặng 3).

Mọi sự kiện sổ doanh thu nghe + phiếu hoàn lập / đóng + liệu trình trả trước / dừng /
sửa → tính lại các phần bị chạm của khách rồi ghi phần chênh
(`services/tai_chinh/so_nghia_vu.py`), đúng ngày của từng việc dù worker trễ
(`events/chup_so.py`). Lượt bị chạm: cùng cách sổ doanh thu tìm. Khách bị chạm: khách
của các lượt ấy + ``clinic_patient_id`` trong payload (liệu trình, khách trả thuốc).
Phát lại lịch sử thì im: số đọc bây giờ không phải số lúc ấy.
"""

from __future__ import annotations

import asyncpg

from clinicai.events.catalogue import SO_NGHIA_VU
from clinicai.events.chup_so import ghi_dung_luc
from clinicai.events.worker import SuKienDaNhan, dang_ky


async def ghi_so_nghia_vu(conn: asyncpg.Connection, su_kien: SuKienDaNhan) -> None:
    await ghi_dung_luc(conn, su_kien, SO_NGHIA_VU)


dang_ky(SO_NGHIA_VU, ghi_so_nghia_vu)

__all__ = ["ghi_so_nghia_vu"]
