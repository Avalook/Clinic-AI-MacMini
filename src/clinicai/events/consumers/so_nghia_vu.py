"""Khối SỔ NGHĨA VỤ nghe sự kiện làm đổi ví / nhận trước / chờ hoàn / khách nợ
(kế hoạch tài chính chặng 3).

Mọi sự kiện sổ doanh thu nghe + phiếu hoàn lập / đóng + liệu trình trả trước / dừng /
sửa → tính lại các phần bị chạm của khách rồi ghi phần chênh
(`services/tai_chinh/so_nghia_vu.py`). Lượt bị chạm: cùng cách sổ doanh thu tìm.
Khách bị chạm: khách của các lượt ấy + ``clinic_patient_id`` trong payload (liệu
trình, khách trả thuốc). Phát lại lịch sử thì im: số đọc bây giờ không phải số lúc ấy.
"""

from __future__ import annotations

from datetime import UTC, datetime

import asyncpg

from clinicai.events.catalogue import SO_NGHIA_VU
from clinicai.events.consumers.so_doanh_thu import cac_luot
from clinicai.events.worker import SuKienDaNhan, dang_ky
from clinicai.services.tai_chinh.so_nghia_vu import ghi_chenh_nghia_vu


async def ghi_so_nghia_vu(conn: asyncpg.Connection, su_kien: SuKienDaNhan) -> None:
    if su_kien.la_phat_lai:
        return
    luot = await cac_luot(conn, su_kien)
    kh = su_kien.payload.get("clinic_patient_id")
    khach = [str(kh)] if kh else []
    if not luot and not khach:
        return
    luc = su_kien.occurred_at
    if not isinstance(luc, datetime):
        luc = datetime.now(UTC)
    await ghi_chenh_nghia_vu(
        conn,
        clinic_id=su_kien.clinic_id,
        visit_ids=luot,
        khach_ids=khach,
        luc=luc,
        su_kien_id=su_kien.event_id,
        su_kien_ten=su_kien.event_type,
        boi=su_kien.actor_staff_id,
    )


dang_ky(SO_NGHIA_VU, ghi_so_nghia_vu)

__all__ = ["ghi_so_nghia_vu"]
