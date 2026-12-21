"""Doanh thu — đọc từ sổ doanh thu (``so_doanh_thu``), chia theo giờ sự việc.

Doanh thu ghi khi dịch vụ LÀM XONG (thuốc, vật tư: lúc thu), theo giá trị sau giảm;
hoàn tác làm xong, khách trả lại, giảm giá sau là dòng đảo / giảm trừ ở NGÀY XẢY RA —
ngày cũ không đổi số. Dòng DAU_KY (giá trị lúc bật sổ, M4) không phải doanh thu của
ngày nào nên không bao giờ vào tổng.

    gộp       = Σ dòng GHI_NHAN, DIEU_CHINH       (giá trị tăng)
    giảm trừ  = −Σ dòng GIAM_TRU, DAO            (giá trị giảm, số dương)
    thuần     = gộp − giảm trừ
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

import asyncpg

NHOM = ("KHAM", "DICH_VU", "LIEU_TRINH", "THUOC", "VAT_TU")
_TANG = ("GHI_NHAN", "DIEU_CHINH")


async def doanh_thu_thuan(
    conn: asyncpg.Connection,
    *,
    clinic_id: str,
    clinic_patient_id: str,
    tu: datetime,
    den: datetime,
) -> int:
    """Doanh thu thuần (VND) của khách trong ``[tu, den)``: ghi nhận − đảo − giảm."""
    v = await conn.fetchval(
        """
        SELECT coalesce(sum(so_tien), 0) FROM public.so_doanh_thu
         WHERE clinic_id = $1::uuid AND clinic_patient_id = $2::uuid
           AND luc >= $3 AND luc < $4 AND loai <> 'DAU_KY'
        """,
        clinic_id,
        clinic_patient_id,
        tu,
        den,
    )
    return int(v or 0)


def gom_doanh_thu(dong: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Dòng (nhom, loai, tien) → khối doanh thu theo nhóm + tổng. Thuần."""
    theo = {n: {"gop": 0, "giam_tru": 0, "thuan": 0} for n in NHOM}
    for r in dong:
        o = theo[str(r["nhom"])]
        tien = int(r["tien"])
        if str(r["loai"]) in _TANG:
            o["gop"] += tien
        else:
            o["giam_tru"] -= tien
        o["thuan"] += tien
    tong = {k: sum(o[k] for o in theo.values()) for k in ("gop", "giam_tru", "thuan")}
    return {"theo_nhom": theo, "tong": tong}


async def doanh_thu_ky(
    conn: asyncpg.Connection, *, clinic_id: str, tu: datetime, den: datetime
) -> dict[str, Any]:
    """Doanh thu của phòng khám trong ``[tu, den)``, theo nhóm."""
    rows = await conn.fetch(
        """
        SELECT nhom, loai, sum(so_tien) AS tien FROM public.so_doanh_thu
         WHERE clinic_id = $1::uuid AND luc >= $2 AND luc < $3 AND loai <> 'DAU_KY'
         GROUP BY nhom, loai
        """,
        clinic_id,
        tu,
        den,
    )
    return gom_doanh_thu(rows)


__all__ = ["NHOM", "doanh_thu_ky", "doanh_thu_thuan", "gom_doanh_thu"]
