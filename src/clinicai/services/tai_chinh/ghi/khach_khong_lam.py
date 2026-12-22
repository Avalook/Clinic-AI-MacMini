"""Q1 — "Khách không làm dịch vụ này" ở quầy thu (chặng 5, Tuyền chốt 22/12/2026).

KHÔNG có lệnh ghi riêng: bấm nút = bỏ chỉ định (``HoanTacService.huy_chi_dinh``) —
sổ sửa chỉ định, sự kiện ``service_order.cancelled``, sổ doanh thu, sổ nghĩa vụ đi
đúng đường cũ; tiền đã thu tự thành VÍ khách (``nghia_vu.so_du_nguon``), buổi lẻ của
liệu trình thì giữ trong gói. Hoàn tác = hoàn tác bỏ chỉ định
(``SoSuaChiDinhService.hoan_tac``). Module này chỉ giữ ba việc:

1. AI được bỏ (và đặt lại): người có quyền chỉ định như trước; THÊM người thu tiền
   dịch vụ khi dòng ĐÃ THU — khách báo không làm ở quầy, tiền chỉ đổi chỗ sang ví.
2. Danh sách dòng đã thu của một lượt kèm cờ cho màn quầy (màn không tự suy luật).
3. Đặt lại một dòng đã bỏ mà ví khách đã tiêu số ấy → 409, không để ví âm.
"""

from __future__ import annotations

from typing import Any

import asyncpg

from clinicai.api.exceptions import ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.permissions.can import can, doi_quyen
from clinicai.services.lenh_kham_core import ma_uuid

QUYEN_CHI_DINH = "clinical.order.place"
QUYEN_THU_DV = "payment.service.collect"
CAU_KHONG_QUYEN = "Bạn không có quyền chỉ định dịch vụ nên không bỏ được chỉ định."


async def tien_con_cua_chi_dinh(conn: asyncpg.Connection, cid: str, oid: str) -> int:
    """Số đã thu (PAID) trừ đã hoàn của một chỉ định — 0 khi chưa thu."""
    from clinicai.services.hoan_tac_service import tien_da_thu_cua_chi_dinh

    t = (await tien_da_thu_cua_chi_dinh(conn, cid, [oid])).get(oid)
    return max(int(t["da_thu"]) - int(t["da_hoan"]), 0) if t else 0


async def doi_quyen_bo_chi_dinh(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    order_id: str,
    *,
    cau: str = CAU_KHONG_QUYEN,
) -> None:
    """MỘT luật cho [Bỏ chỉ định] và [Hoàn tác bỏ]: quyền chỉ định; hoặc quyền thu
    tiền dịch vụ khi dòng đã thu. Chưa thu thì vẫn chỉ người chỉ định (đổi việc
    lâm sàng, không phải việc tiền)."""
    if await tien_con_cua_chi_dinh(conn, identity.clinic_id, order_id) > 0 and not (
        await can(conn, identity, QUYEN_CHI_DINH)
    ):
        await doi_quyen(conn, identity, QUYEN_THU_DV, cau=cau)
        return
    await doi_quyen(conn, identity, QUYEN_CHI_DINH, cau=cau)


async def chan_vi_am_cua_luot(
    conn: asyncpg.Connection, cid: str, visit_id: str
) -> None:
    """Gọi SAU khi đặt lại chỉ định đã bỏ (trong cùng giao dịch): tiền của nó đã rời
    ví về dòng; nếu ví đã tiêu số ấy cho lượt khác thì ví âm → 409, cả lệnh huỷ."""
    from clinicai.services.tai_chinh.vi import chan_vi_am

    await chan_vi_am(conn, cid, await khach_cua_luot(conn, cid, visit_id))


async def khach_cua_luot(
    conn: asyncpg.Connection, cid: str, visit_id: str
) -> str | None:
    khach = await conn.fetchval(
        "SELECT clinic_patient_id::text FROM public.visit"
        " WHERE clinic_id = $1::uuid AND visit_id = $2::uuid",
        cid,
        visit_id,
    )
    return None if khach is None else str(khach)


_DONG_SQL = """
SELECT o.id::text AS order_id, o.service_name AS ten, o.exec_status,
       o.execution_status,
       EXISTS (SELECT 1 FROM public.lieu_trinh_buoi b
                WHERE b.clinic_id = o.clinic_id AND b.service_order_id = o.id
                  AND b.go_luc IS NULL) AS giu_trong_goi
  FROM public.service_order o
 WHERE o.clinic_id = $1::uuid AND o.visit_id = $2::uuid
   AND o.exec_status NOT IN ('cancelled', 'not_performed', 'draft', 'performed')
   AND coalesce(o.execution_status, '') <> 'COMPLETED'
 ORDER BY o.created_at, o.id
"""


async def dong_da_thu_cua_luot(
    pool: asyncpg.Pool, identity: StaffIdentity, visit_id: object
) -> dict[str, Any]:
    """Các dòng dịch vụ ĐÃ THU, chưa làm xong của một lượt, kèm cờ cho nút
    "Khách không làm dịch vụ này". Lượt rác → danh sách rỗng (không ném)."""
    from clinicai.services.hoan_tac_service import tien_da_thu_cua_chi_dinh
    from clinicai.services.luot_kham_rules import chan_bo_chi_dinh

    try:
        vid = ma_uuid(visit_id, "Mã lượt không hợp lệ.")
    except ValidationError:  # đầu vào rác: trả rỗng, không 4xx/500
        return {"visit_id": None, "co_quyen": False, "dong": []}
    cid = identity.clinic_id
    async with pool.acquire() as conn:
        rows = await conn.fetch(_DONG_SQL, cid, vid)
        tien = await tien_da_thu_cua_chi_dinh(conn, cid, [r["order_id"] for r in rows])
        co_quyen = await can(conn, identity, QUYEN_CHI_DINH) or await can(
            conn, identity, QUYEN_THU_DV
        )
    dong = []
    for r in rows:
        t = tien.get(r["order_id"])
        con = max(int(t["da_thu"]) - int(t["da_hoan"]), 0) if t else 0
        if con <= 0:
            continue
        chan = chan_bo_chi_dinh(
            exec_status=r["exec_status"], execution_status=r["execution_status"]
        )
        dong.append(
            {
                "order_id": r["order_id"],
                "ten": r["ten"],
                "so_tien": con,
                "giu_trong_goi": bool(r["giu_trong_goi"]),
                "duoc": co_quyen and chan is None,
                "ly_do_khong": chan[1] if chan else None,
            }
        )
    return {"visit_id": vid, "co_quyen": co_quyen, "dong": dong}


__all__ = [
    "QUYEN_CHI_DINH",
    "QUYEN_THU_DV",
    "chan_vi_am_cua_luot",
    "doi_quyen_bo_chi_dinh",
    "dong_da_thu_cua_luot",
    "tien_con_cua_chi_dinh",
]
