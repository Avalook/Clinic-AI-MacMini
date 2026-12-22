"""Q4 — [Làm đợt sau] / [Bỏ hẹn] cho "Dịch vụ đã về còn chờ" (chặng 5, 22/12/2026).

Một dòng SỰ VIỆC trong ``hen_lam_dot_sau``: không đổi tiền (vẫn là nhận trước của
khách), không đổi chỉ định (khách quay lại thì bàn khám [Làm hôm nay] như cũ). Dòng
còn hiệu lực thì dịch vụ rời danh sách chờ (``doc/da_ve_con_cho.py``). Bỏ hẹn = đóng
dòng (trigger chỉ cho đóng một lần, không xoá) — lệnh bù của đúng bước ấy.
Hai người bấm cùng lúc: chỉ mục duy nhất một-hẹn-còn-hiệu-lực ở Postgres chọn một.
"""

from __future__ import annotations

from typing import Any

import asyncpg

from clinicai.api.exceptions import ConflictError
from clinicai.api.identity import StaffIdentity
from clinicai.core.exceptions import SafetyGateError
from clinicai.events.catalogue_tai_chinh import HenLamDotSau
from clinicai.events.emit import emit_event, nguoi
from clinicai.services.hoan_tac_service import doc_ly_do
from clinicai.services.lenh_kham_core import ma_uuid
from clinicai.services.tai_chinh.doc.da_ve_con_cho import (
    co_quyen_xu_ly,
    dich_vu_da_ve_con_cho,
)

CAU_KHONG_QUYEN = (
    "Bạn cần quyền thu tiền dịch vụ (hoặc quyền chỉ định) để xử lý dịch vụ khách"
    " đã về còn chờ."
)
CAU_KHONG_CON = "Dịch vụ này không còn ở danh sách chờ xử lý. Tải lại để xem số mới."
CAU_DA_BO = "Lần hẹn này đã được bỏ. Tải lại để xem số mới."

_GHI_SQL = """
INSERT INTO public.hen_lam_dot_sau (clinic_id, service_order_id, ghi_chu, boi)
VALUES ($1::uuid, $2::uuid, $3, $4::uuid)
RETURNING id::text
"""
_BO_SQL = """
UPDATE public.hen_lam_dot_sau h
   SET bo_luc = now(), bo_boi = $3::uuid, ly_do_bo = $4
  FROM public.service_order o
 WHERE h.clinic_id = $1::uuid AND h.id = $2::uuid AND h.bo_luc IS NULL
   AND o.clinic_id = h.clinic_id AND o.id = h.service_order_id
RETURNING h.service_order_id::text AS order_id, o.visit_id::text AS visit_id
"""


async def hen_lam_dot_sau(
    pool: asyncpg.Pool,
    identity: StaffIdentity,
    *,
    order_id: object,
    ghi_chu: object = None,
) -> dict[str, Any]:
    """[Làm đợt sau]. Dịch vụ không còn trong danh sách chờ → 409."""
    oid = ma_uuid(order_id, "Mã chỉ định không hợp lệ.")
    gc = doc_ly_do(ghi_chu)
    cid = identity.clinic_id
    async with pool.acquire() as conn, conn.transaction():
        if not await co_quyen_xu_ly(conn, identity):
            raise SafetyGateError(CAU_KHONG_QUYEN)
        vid = await conn.fetchval(
            "SELECT visit_id::text FROM public.service_order"
            " WHERE clinic_id = $1::uuid AND id = $2::uuid FOR UPDATE",
            cid,
            oid,
        )
        con = await dich_vu_da_ve_con_cho(
            conn, cid, visit_ids=[vid] if vid else [], ca_co_so_ngung=True
        )
        if vid is None or not any(
            r["order_id"] == oid and r["hen_id"] is None for r in con
        ):
            raise ConflictError(CAU_KHONG_CON)
        try:
            hid = await conn.fetchval(_GHI_SQL, cid, oid, gc, identity.staff_id)
        except asyncpg.UniqueViolationError:
            raise ConflictError(CAU_KHONG_CON) from None
        await emit_event(
            conn,
            ten="service_order.deferred",
            clinic_id=cid,
            aggregate_id=hid,
            payload=HenLamDotSau(hen_id=hid, order_id=oid, visit_id=vid),
            boi=nguoi(identity),
            correlation_id=vid,
        )
    return {"hen_id": hid, "order_id": oid}


async def bo_hen_lam_dot_sau(
    pool: asyncpg.Pool, identity: StaffIdentity, *, hen_id: object, ly_do: object
) -> dict[str, Any]:
    """[Bỏ hẹn] — đóng dòng hẹn, dịch vụ về lại danh sách chờ."""
    hid = ma_uuid(hen_id, "Mã lần hẹn không hợp lệ.")
    ly = doc_ly_do(ly_do)
    cid = identity.clinic_id
    async with pool.acquire() as conn, conn.transaction():
        if not await co_quyen_xu_ly(conn, identity):
            raise SafetyGateError(CAU_KHONG_QUYEN)
        r = await conn.fetchrow(_BO_SQL, cid, hid, identity.staff_id, ly)
        if r is None:
            raise ConflictError(CAU_DA_BO)
        await emit_event(
            conn,
            ten="service_order.deferral_undone",
            clinic_id=cid,
            aggregate_id=hid,
            payload=HenLamDotSau(
                hen_id=hid, order_id=r["order_id"], visit_id=r["visit_id"]
            ),
            boi=nguoi(identity),
            correlation_id=r["visit_id"],
        )
    return {"hen_id": hid, "order_id": r["order_id"]}


__all__ = [
    "CAU_DA_BO",
    "CAU_KHONG_CON",
    "CAU_KHONG_QUYEN",
    "bo_hen_lam_dot_sau",
    "hen_lam_dot_sau",
]
