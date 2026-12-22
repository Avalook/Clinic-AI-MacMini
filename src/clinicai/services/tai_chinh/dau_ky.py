"""Nạp số dư ĐẦU KỲ của sổ doanh thu và sổ nghĩa vụ (kế hoạch tài chính M4).

Chạy MỘT lần sau khi bật sổ, trong worker: mọi lượt mở trước mốc được tính bằng
đúng hai hàm ghi sổ, ra dòng ``DAU_KY`` — khách nợ, tiền thừa, tiền nhận trước của
lượt cũ có mặt trong sổ dù không ai chạm lại lượt ấy.

Nạp chưa xong thì hai bên nghe của hai sổ CHỜ (``loc_ben_nhan``): chạy trước sẽ
ghi số SAU sự kiện thành đầu kỳ, mất phần phát sinh của sự kiện đó.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import asyncpg
import structlog

from clinicai.events.catalogue import SO_DOANH_THU, SO_NGHIA_VU
from clinicai.services.tai_chinh.so_doanh_thu import ghi_chenh_doanh_thu
from clinicai.services.tai_chinh.so_nghia_vu import ghi_chenh_nghia_vu

logger = structlog.get_logger()

#: Số lượt mỗi vòng worker — đủ nhỏ để nhịp tim và hẹn giờ không bị bỏ đói.
LUOT_MOI_VONG = 200
#: Số lượt mỗi giao dịch (giữ khoá theo khách tới hết giao dịch).
LUOT_MOI_NHOM = 50

_BEN_NHAN_SO = (SO_DOANH_THU, SO_NGHIA_VU)

# Vòng đầu dời mốc về lúc này: mọi lượt đã có đều là "trước sổ".
_MO_SQL = """
UPDATE public.tai_chinh_moc
   SET bat_dau = clock_timestamp(), nap_bat_dau = clock_timestamp()
 WHERE NOT nap_xong AND nap_bat_dau IS NULL
"""

_MOC_SQL = """
SELECT clinic_id::text AS clinic_id, bat_dau, nap_den, nap_den_id::text AS nap_den_id
  FROM public.tai_chinh_moc
 WHERE NOT nap_xong
"""

_LO_SQL = """
SELECT visit_id::text AS visit_id, created_at
  FROM public.visit
 WHERE clinic_id = $1::uuid AND created_at < $2
   AND (created_at, visit_id) < ($3, $4::uuid)
 ORDER BY created_at DESC, visit_id DESC
 LIMIT $5
"""


async def _nap_luot(
    pool: asyncpg.Pool, clinic_id: str, visit_ids: Sequence[str], luc: datetime
) -> None:
    async with pool.acquire() as conn, conn.transaction():
        await ghi_chenh_doanh_thu(
            conn, clinic_id=clinic_id, visit_ids=visit_ids, luc=luc
        )
        await ghi_chenh_nghia_vu(
            conn, clinic_id=clinic_id, visit_ids=visit_ids, luc=luc
        )


async def _nap_nhom(
    pool: asyncpg.Pool, clinic_id: str, visit_ids: Sequence[str], luc: datetime
) -> None:
    """Cả nhóm một giao dịch cho nhanh; nhóm hỏng thì nạp lại từng lượt để một
    lượt hỏng không chặn cả sổ."""
    try:
        await _nap_luot(pool, clinic_id, visit_ids, luc)
        return
    except Exception:  # noqa: BLE001
        logger.warning("tai_chinh_nap_dau_ky_nhom_hong", so_luot=len(visit_ids))
    for v in visit_ids:
        try:
            await _nap_luot(pool, clinic_id, [v], luc)
        except Exception:  # noqa: BLE001
            logger.exception("tai_chinh_nap_dau_ky_luot_hong", visit_id=v)


async def _nap_mot_lo(pool: asyncpg.Pool, moc: asyncpg.Record, so_luot: int) -> None:
    clinic_id = moc["clinic_id"]
    async with pool.acquire() as conn:
        lo = await conn.fetch(
            _LO_SQL,
            clinic_id,
            moc["bat_dau"],
            moc["nap_den"] or moc["bat_dau"],
            moc["nap_den_id"] or "ffffffff-ffff-ffff-ffff-ffffffffffff",
            so_luot,
        )
    ids = [str(r["visit_id"]) for r in lo]
    for i in range(0, len(ids), LUOT_MOI_NHOM):
        await _nap_nhom(pool, clinic_id, ids[i : i + LUOT_MOI_NHOM], moc["bat_dau"])
    cuoi = lo[-1] if lo else None
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE public.tai_chinh_moc SET nap_den = coalesce($2, nap_den),"
            " nap_den_id = coalesce($3::uuid, nap_den_id), nap_xong = $4"
            " WHERE clinic_id = $1::uuid",
            clinic_id,
            cuoi["created_at"] if cuoi else None,
            cuoi["visit_id"] if cuoi else None,
            len(lo) < so_luot,
        )


async def nap_mot_vong(pool: asyncpg.Pool, so_luot: int = LUOT_MOI_VONG) -> bool:
    """Một lô cho mỗi phòng khám chưa xong. ``True`` = còn. Không bao giờ ném."""
    try:
        async with pool.acquire() as conn:
            await conn.execute(_MO_SQL)
            mocs = await conn.fetch(_MOC_SQL)
        for m in mocs:
            await _nap_mot_lo(pool, m, so_luot)
        async with pool.acquire() as conn:
            return bool(await conn.fetchval(f"SELECT EXISTS ({_MOC_SQL})"))
    except Exception:  # noqa: BLE001
        logger.exception("tai_chinh_nap_dau_ky_hong")
        return True


async def loc_ben_nhan(
    pool: asyncpg.Pool, ben_nhan: Sequence[str], con_nap: bool
) -> tuple[list[str], bool]:
    """(bên nghe được chạy vòng này, còn phải nạp nữa không)."""
    if con_nap:
        con_nap = await nap_mot_vong(pool)
    if con_nap:
        return [b for b in ben_nhan if b not in _BEN_NHAN_SO], True
    return list(ben_nhan), False


__all__ = ["LUOT_MOI_VONG", "loc_ben_nhan", "nap_mot_vong"]
