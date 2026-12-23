"""Ghi sổ doanh thu — MỘT chỗ ghi (kế hoạch tài chính mục 4.1, 4.2).

Khuôn sổ nợ (``so_no_service.ghi_chenh_lech``): đọc giá trị HIỆN TẠI của mọi nguồn
thuộc các lượt bị chạm (``gia_tri.gia_tri_cac_luot``), so với dòng cuối của từng nguồn
trong sổ, khác thì thêm một dòng chênh ở giờ của sự kiện. Postgres ép giá trị sau =
trước + chênh (trigger) và một sự kiện ghi một lần mỗi nguồn (chỉ mục duy nhất), nên
sự kiện tới trễ, tới hai lần vẫn ra một kết quả; ngày cũ không bao giờ đổi số.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

import asyncpg

from clinicai.services.tai_chinh.gia_tri import DongNguon, Nguon, gia_tri_cac_luot


def loai_chenh(truoc: int | None, sau: int, *, truoc_moc: bool) -> str | None:
    """Vì sao giá trị của nguồn đổi. ``None`` = không đổi, không ghi.

    ``truoc_moc``: nguồn thuộc lượt mở trước khi bật sổ (M4) — lần đầu chạm tới ghi
    DAU_KY (giá trị đang có), không tính vào doanh thu ngày chạm."""
    cu = truoc or 0
    if sau == cu:
        return None
    if truoc is None and truoc_moc:
        return "DAU_KY"
    if cu == 0:
        return "GHI_NHAN"
    if sau == 0:
        return "DAO"
    return "GIAM_TRU" if sau < cu else "DIEU_CHINH"


_CUOI_SQL = """
WITH khoa AS (
    SELECT DISTINCT nguon_loai, nguon_id FROM public.so_doanh_thu
     WHERE clinic_id = $1::uuid AND visit_id::text = ANY($2::text[])
    UNION
    SELECT split_part(k, '|', 1), split_part(k, '|', 2) FROM unnest($3::text[]) k
)
SELECT DISTINCT ON (s.nguon_loai, s.nguon_id)
       s.nguon_loai, s.nguon_id, s.so_du_nguon, s.visit_id::text AS visit_id, s.nhom,
       s.loai = 'DAU_KY' AND s.ghi_luc >= $4::timestamptz AS dau_ky_sau_chup
  FROM public.so_doanh_thu s
  JOIN khoa k ON k.nguon_loai = s.nguon_loai AND k.nguon_id = s.nguon_id
 WHERE s.clinic_id = $1::uuid
 ORDER BY s.nguon_loai, s.nguon_id, s.seq DESC
"""

_LUOT_SQL = """
SELECT v.visit_id::text AS visit_id, v.clinic_patient_id::text AS khach,
       v.created_at < coalesce(m.bat_dau, '-infinity') AS truoc_moc
  FROM public.visit v
  LEFT JOIN public.tai_chinh_moc m ON m.clinic_id = v.clinic_id
 WHERE v.clinic_id = $1::uuid AND v.visit_id::text = ANY($2::text[])
"""

_GHI_SQL = """
INSERT INTO public.so_doanh_thu (
    clinic_id, visit_id, clinic_patient_id, nguon_loai, nguon_id, nhom, loai,
    so_tien, so_du_nguon, su_kien_id, su_kien_ten, boi, luc)
VALUES ($1::uuid, $2::uuid, $3::uuid, $4, $5, $6, $7, $8, $9, $10::uuid, $11,
        $12::uuid, $13)
ON CONFLICT (clinic_id, su_kien_id, nguon_loai, nguon_id)
    WHERE su_kien_id IS NOT NULL DO NOTHING
"""


def can_ghi(
    hien: Mapping[Nguon, tuple[DongNguon, int]],
    cuoi: Mapping[Nguon, Mapping[str, Any]],
    truoc_moc: Mapping[str, bool],
) -> list[tuple[str, str, str, str, str, int, int]]:
    """Các dòng phải ghi: (visit, loại nguồn, mã nguồn, nhóm, loại, chênh, sau).

    Nguồn có trong sổ mà không còn trong các lượt (dòng thuốc của lần thu đã huỷ…)
    về 0. Thuần."""
    out: list[tuple[str, str, str, str, str, int, int]] = []
    for k in sorted(hien.keys() | cuoi.keys()):
        c = cuoi.get(k)
        if k in hien:
            d, sau = hien[k]
            visit, nhom = d.visit_id, d.nhom
        else:
            assert c is not None
            sau, visit, nhom = 0, str(c["visit_id"]), str(c["nhom"])
        truoc = int(c["so_du_nguon"]) if c is not None else None
        loai = loai_chenh(truoc, sau, truoc_moc=truoc_moc.get(visit, False))
        if loai is not None:
            out.append((visit, k[0], k[1], nhom, loai, sau - (truoc or 0), sau))
    return out


async def giu_luot(
    conn: asyncpg.Connection, clinic_id: str, visit_ids: Sequence[str]
) -> None:
    """Giữ các lượt trước khi khoá khách — cùng thứ tự lượt → khách với các lệnh thu
    tiền. Để dòng sổ tự giữ lượt lúc INSERT (khoá ngoại) thì thứ tự ngược lại, hai
    bên chờ nhau và Postgres huỷ một bên."""
    await conn.execute(
        "SELECT 1 FROM public.visit WHERE clinic_id = $1::uuid"
        " AND visit_id::text = ANY($2::text[]) ORDER BY visit_id FOR KEY SHARE",
        clinic_id,
        list(visit_ids),
    )


async def khoa_khach_doanh_thu(
    conn: asyncpg.Connection, clinic_id: str, khach: str
) -> None:
    """Khoá giao dịch theo khách: hai sự kiện cùng khách ghi sổ lần lượt."""
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtext($1))",
        f"so_doanh_thu_khach:{clinic_id}:{khach}",
    )


async def doanh_thu_phai_ghi(
    conn: asyncpg.Connection,
    clinic_id: str,
    visit_ids: Sequence[str],
    hien: Mapping[Nguon, tuple[DongNguon, int]] | None = None,
    chup_luc: datetime | None = None,
) -> tuple[list[tuple[str, str, str, str, str, int, int]], dict[str, str]]:
    """(các dòng sổ còn thiếu so với số của các lượt, {lượt: khách}). Chỉ đọc; rỗng =
    sổ đúng. ``hien``, ``chup_luc``: xem ``ghi_chenh_doanh_thu``."""
    ids = list(visit_ids)
    if hien is None:
        hien = await gia_tri_cac_luot(conn, clinic_id, ids)
    rows = await conn.fetch(
        _CUOI_SQL, clinic_id, ids, [f"{a}|{b}" for a, b in hien], chup_luc
    )
    cuoi = {(str(r["nguon_loai"]), str(r["nguon_id"])): r for r in rows}
    bo = {k for k, r in cuoi.items() if r["dau_ky_sau_chup"]}
    hien = {k: v for k, v in hien.items() if k not in bo}
    cuoi = {k: r for k, r in cuoi.items() if k not in bo}
    # Nguồn đã rời sang lượt ngoài tập: cần khách + mốc của lượt ấy.
    tat_ca = sorted(set(ids) | {str(r["visit_id"]) for r in rows})
    luot = await conn.fetch(_LUOT_SQL, clinic_id, tat_ca)
    moc = {str(r["visit_id"]): bool(r["truoc_moc"]) for r in luot}
    khach = {str(r["visit_id"]): str(r["khach"]) for r in luot}
    return can_ghi(hien, cuoi, moc), khach


async def ghi_chenh_doanh_thu(
    conn: asyncpg.Connection,
    *,
    clinic_id: str,
    visit_ids: Sequence[str],
    luc: datetime,
    su_kien_id: str | None = None,
    su_kien_ten: str | None = None,
    boi: str | None = None,
    hien: Mapping[Nguon, tuple[DongNguon, int]] | None = None,
    chup_luc: datetime | None = None,
) -> int:
    """Tính lại mọi nguồn của các lượt, ghi phần chênh. Trả số dòng đã thêm.

    ``hien``: số đã đọc / đã chụp sẵn (``events/chup_so.py``). ``chup_luc``: giờ chụp
    — nguồn được nạp đầu kỳ SAU giờ ấy thì đầu kỳ đã gồm việc này, bỏ qua."""
    ids = sorted({str(v) for v in visit_ids if v})
    if not ids:
        return 0
    async with conn.transaction():
        await giu_luot(conn, clinic_id, ids)
        luot = await conn.fetch(_LUOT_SQL, clinic_id, ids)
        # Khoá theo KHÁCH, thứ tự cố định: hai sự kiện cùng khách tính lần lượt.
        for kh in sorted({str(r["khach"]) for r in luot}):
            await khoa_khach_doanh_thu(conn, clinic_id, kh)
        dong, khach = await doanh_thu_phai_ghi(conn, clinic_id, ids, hien, chup_luc)
        so = 0
        for visit, nl, nid, nhom, loai, chenh, sau in dong:
            kq = await conn.execute(
                _GHI_SQL,
                clinic_id,
                visit,
                khach[visit],
                nl,
                nid,
                nhom,
                loai,
                chenh,
                sau,
                su_kien_id,
                su_kien_ten,
                boi,
                luc,
            )
            so += int(kq.split()[-1])
        return so


__all__ = [
    "can_ghi",
    "doanh_thu_phai_ghi",
    "ghi_chenh_doanh_thu",
    "khoa_khach_doanh_thu",
    "loai_chenh",
]
