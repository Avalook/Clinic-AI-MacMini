"""Hai sổ tài chính ghi đúng NGÀY của từng việc dù worker chạy trễ (lỗi T2).

Sổ doanh thu và sổ nghĩa vụ ghi phần chênh giữa số hiện tại và dòng cuối, ở giờ của
sự kiện. Đọc trễ thì "số hiện tại" đã gồm việc xảy ra sau. Nên:

- Lúc PHÁT (``chup_luc_phat``, trong chính giao dịch của cú bấm): chụp số của khách,
  cất ở dòng giao. Chụp hỏng thì thôi — không bao giờ làm hỏng cú bấm; việc ấy ghi
  như trước khi có bản chụp.
- Lúc GHI (``ghi_dung_luc``): các việc trước của cùng khách chưa vào sổ được ghi bù
  trước, bằng bản chụp và giờ của CHÍNH chúng. Tới việc đang làm: chưa có việc nào
  sau thì đọc số hiện tại (đường thường ngày); có rồi thì dùng bản chụp.

Các sự kiện cùng một giao dịch (cùng ``occurred_at``) là một lần đổi: bản chụp giữa
chừng chưa đủ, nên lấy bản chụp cuối cùng của giao dịch ấy.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import asyncpg
import structlog

from clinicai.events.catalogue import SO_DOANH_THU, SO_NGHIA_VU
from clinicai.events.worker import SuKienDaNhan
from clinicai.services.tai_chinh.doc.nghia_vu import SoDu
from clinicai.services.tai_chinh.gia_tri import DongNguon, Nguon, gia_tri_cac_luot
from clinicai.services.tai_chinh.nghia_vu import khoa_khach
from clinicai.services.tai_chinh.so_doanh_thu import (
    ghi_chenh_doanh_thu,
    khoa_khach_doanh_thu,
)
from clinicai.services.tai_chinh.so_nghia_vu import doc_so_du, ghi_chenh_nghia_vu

logger = structlog.get_logger()

HAI_SO = (SO_DOANH_THU, SO_NGHIA_VU)

_KHACH_SQL = """
SELECT DISTINCT clinic_patient_id::text AS khach FROM public.visit
 WHERE clinic_id = $1::uuid AND visit_id::text = ANY($2::text[])
   AND clinic_patient_id IS NOT NULL
"""

_CHO_SQL = """
SELECT d.event_id::text AS event_id, d.chup, d.created_at, e.seq, e.occurred_at,
       e.event_type, e.actor_staff_id::text AS boi
  FROM public.event_delivery d
  JOIN public.domain_event e ON e.event_id = d.event_id
 WHERE d.clinic_id = $1::uuid AND d.consumer = $2 AND d.chup IS NOT NULL
   AND d.clinic_patient_id::text = ANY($3::text[])
 ORDER BY e.seq
   FOR UPDATE OF d NOWAIT
"""

_XONG_SQL = """
UPDATE public.event_delivery SET chup = NULL, chup_xong_luc = now()
 WHERE event_id = $1::uuid AND consumer = $2
"""


@dataclass(frozen=True)
class BanChup:
    """Một việc chưa vào sổ. ``dong``: {khoá: dòng đã chụp}."""

    event_id: str
    seq: int
    luc: datetime
    ten: str
    boi: str | None
    chup_luc: datetime
    luot: tuple[str, ...]
    dong: Mapping[tuple[str, str], Sequence[Any]]


def _doc_ban_chup(r: Mapping[str, Any]) -> BanChup:
    c = json.loads(r["chup"])
    return BanChup(
        str(r["event_id"]),
        int(r["seq"]),
        r["occurred_at"],
        str(r["event_type"]),
        r["boi"],
        r["created_at"],
        tuple(c["luot"]),
        {(str(d[0]), str(d[1])): d for d in c["dong"]},
    )


def dong_cuoi_giao_dich(
    x: BanChup, cho: Sequence[BanChup], so: str
) -> dict[tuple[str, str], Sequence[Any]]:
    """Dòng của việc ``x`` lấy từ bản chụp CUỐI cùng giao dịch có phủ nó. Thuần.

    Sổ doanh thu phủ theo lượt (nguồn biến mất khỏi lượt phải thấy được); sổ nghĩa
    vụ phủ theo phần của khách (phần luôn có mặt, kể cả số 0)."""
    cung = [y for y in cho if y.luc == x.luc]
    out: dict[tuple[str, str], Sequence[Any]] = {}
    if so == SO_NGHIA_VU:
        for k in x.dong:
            out[k] = max((y for y in cung if k in y.dong), key=lambda y: y.seq).dong[k]
        return out
    for v in x.luot:
        cuoi = max((y for y in cung if v in y.luot), key=lambda y: y.seq)
        out.update({k: d for k, d in cuoi.dong.items() if d[2] == v})
    return out


async def _pham_vi(
    conn: asyncpg.Connection, clinic_id: str, chu: Mapping[str, Any]
) -> tuple[list[str], list[str]]:
    """(lượt, khách) mà sự kiện chạm tới — cùng luật lúc phát và lúc ghi."""
    from clinicai.events.consumers.so_doanh_thu import cac_luot

    luot = await cac_luot(conn, clinic_id, chu)
    khach = {str(r["khach"]) for r in await conn.fetch(_KHACH_SQL, clinic_id, luot)}
    if kh := chu.get("clinic_patient_id"):
        khach.add(str(kh))
    return luot, sorted(khach)


async def chup_luc_phat(
    conn: asyncpg.Connection,
    clinic_id: str,
    chu: Mapping[str, Any],
    ben_nhan: Sequence[str],
) -> dict[str, tuple[str, str]]:
    """{bên nhận: (khách, nội dung chụp)} cho sự kiện có payload ``chu``.
    Không bao giờ ném."""
    can = [b for b in ben_nhan if b in HAI_SO]
    try:
        async with conn.transaction():
            luot, khach = await _pham_vi(conn, clinic_id, chu)
            if len(khach) != 1:  # không rõ của ai: ghi theo đường cũ
                return {}
            nguon = await gia_tri_cac_luot(conn, clinic_id, luot)
            du = await doc_so_du(conn, clinic_id, luot, khach, nguon)
    except Exception:  # noqa: BLE001 — sổ không được làm hỏng cú bấm
        logger.exception("chup_so_hong", ben_nhan=can)
        return {}
    dong: dict[str, list[list[Any]]] = {
        SO_DOANH_THU: [
            [*k, d.visit_id, d.nhom, gia] for k, (d, gia) in sorted(nguon.items())
        ],
        SO_NGHIA_VU: [
            [*k, s.vi, s.nhan_truoc, s.cho_hoan, s.khach_no, s.no_da_xoa]
            for k, s in sorted(du.items())
        ],
    }
    return {b: (khach[0], json.dumps({"luot": luot, "dong": dong[b]})) for b in can}


async def _ghi_ban_chup(
    conn: asyncpg.Connection, clinic_id: str, so: str, x: BanChup, cho: list[BanChup]
) -> None:
    dong = dong_cuoi_giao_dich(x, cho, so)
    chung: dict[str, Any] = {
        "clinic_id": clinic_id,
        "luc": x.luc,
        "su_kien_id": x.event_id,
        "su_kien_ten": x.ten,
        "boi": x.boi,
        "chup_luc": x.chup_luc,
    }
    if so == SO_DOANH_THU:
        gia: dict[Nguon, tuple[DongNguon, int]] = {
            k: (DongNguon(k[0], k[1], str(d[2]), str(d[3]), True), int(d[4]))
            for k, d in dong.items()
        }
        await ghi_chenh_doanh_thu(conn, visit_ids=x.luot, hien=gia, **chung)
    else:
        du = {k: SoDu(*(int(n) for n in d[2:])) for k, d in dong.items()}
        khach = sorted({k[0] for k in du})
        await ghi_chenh_nghia_vu(
            conn, visit_ids=x.luot, khach_ids=khach, hien=du, **chung
        )
    await conn.execute(_XONG_SQL, x.event_id, so)


async def ghi_dung_luc(
    conn: asyncpg.Connection, su_kien: SuKienDaNhan, so: str
) -> None:
    """Đưa một sự kiện vào sổ ``so``, sau mọi việc trước của cùng khách."""
    if su_kien.la_phat_lai:
        return
    cid = su_kien.clinic_id
    luot, khach = await _pham_vi(conn, cid, su_kien.payload)
    if not khach:
        return
    khoa = khoa_khach_doanh_thu if so == SO_DOANH_THU else khoa_khach
    for kh in khach:
        await khoa(conn, cid, kh)
    if await conn.fetchval(
        "SELECT chup_xong_luc IS NOT NULL FROM public.event_delivery"
        " WHERE event_id = $1::uuid AND consumer = $2",
        su_kien.event_id,
        so,
    ):
        return  # việc sau đã ghi bù cho việc này
    # Đọc số TRƯỚC khi tìm việc sau: việc nào đã lọt vào số vừa đọc thì chắc chắn
    # cũng thấy được ở câu tìm.
    nguon = await gia_tri_cac_luot(conn, cid, luot) if so == SO_DOANH_THU else None
    du = await doc_so_du(conn, cid, luot, khach) if so == SO_NGHIA_VU else None
    cho = [_doc_ban_chup(r) for r in await conn.fetch(_CHO_SQL, cid, so, khach)]
    for x in cho:
        if x.seq < su_kien.seq:
            await _ghi_ban_chup(conn, cid, so, x, cho)
    minh = next((x for x in cho if x.event_id == su_kien.event_id), None)
    co_viec_sau = any(x.seq > su_kien.seq and x.luc != su_kien.occurred_at for x in cho)
    if minh is not None and co_viec_sau:
        await _ghi_ban_chup(conn, cid, so, minh, cho)
        return
    luc = su_kien.occurred_at
    chung: dict[str, Any] = {
        "clinic_id": cid,
        "visit_ids": luot,
        "luc": luc if isinstance(luc, datetime) else datetime.now(UTC),
        "su_kien_id": su_kien.event_id,
        "su_kien_ten": su_kien.event_type,
        "boi": su_kien.actor_staff_id,
    }
    if so == SO_DOANH_THU:
        await ghi_chenh_doanh_thu(conn, hien=nguon, **chung)
    else:
        await ghi_chenh_nghia_vu(conn, khach_ids=khach, hien=du, **chung)
    await conn.execute(_XONG_SQL, su_kien.event_id, so)


__all__ = ["BanChup", "chup_luc_phat", "dong_cuoi_giao_dich", "ghi_dung_luc"]
