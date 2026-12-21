"""Khối SỔ DOANH THU nghe sự kiện làm đổi giá trị ghi nhận (kế hoạch tài chính chặng 2).

Làm xong / hoàn tác làm xong / bỏ / khôi phục / mang sang chỉ định, khám xong / mở
lại khám (M1), thu / huỷ phiếu / hoàn tiền, khách trả thuốc → tính lại giá trị mọi
nguồn của các lượt bị chạm rồi ghi phần chênh (`services/tai_chinh/so_doanh_thu.py`).

Lượt bị chạm = lượt của sự kiện + lượt cũ của chỉ định mang sang + các lượt mà tiền
của lần thu / lần hoàn chạm tới (cùng hàm sổ nợ dùng) + các lượt của phiếu trả thuốc.
Phát lại lịch sử thì im: giá trị đọc bây giờ không phải giá trị lúc ấy.
"""

from __future__ import annotations

from datetime import UTC, datetime

import asyncpg

from clinicai.events.catalogue import SO_DOANH_THU
from clinicai.events.consumers.so_no import luot_lien_quan
from clinicai.events.worker import SuKienDaNhan, dang_ky
from clinicai.services.tai_chinh.so_doanh_thu import ghi_chenh_doanh_thu


async def cac_luot(conn: asyncpg.Connection, su_kien: SuKienDaNhan) -> list[str]:
    chu = su_kien.payload
    luot = {str(chu[k]) for k in ("visit_id", "tu_visit_id") if chu.get(k)}
    luot.update(str(v) for v in chu.get("visit_ids") or ())
    luot.update(await luot_lien_quan(conn, su_kien))
    return sorted(luot)


async def ghi_so_doanh_thu(conn: asyncpg.Connection, su_kien: SuKienDaNhan) -> None:
    if su_kien.la_phat_lai:
        return
    luot = await cac_luot(conn, su_kien)
    if not luot:
        return
    luc = su_kien.occurred_at
    if not isinstance(luc, datetime):
        luc = datetime.now(UTC)
    await ghi_chenh_doanh_thu(
        conn,
        clinic_id=su_kien.clinic_id,
        visit_ids=luot,
        luc=luc,
        su_kien_id=su_kien.event_id,
        su_kien_ten=su_kien.event_type,
        boi=su_kien.actor_staff_id,
    )


dang_ky(SO_DOANH_THU, ghi_so_doanh_thu)

__all__ = ["cac_luot", "ghi_so_doanh_thu"]
