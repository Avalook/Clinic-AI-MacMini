"""Bảng "Người thu" của Báo cáo cuối ngày: mỗi người đã thu bao nhiêu, bị huỷ bao nhiêu.

Cộng từ dòng tiền như mọi bảng khác của báo cáo, nên tổng cột Thu và cột Huỷ luôn bằng
ô tổng. Khoản huỷ trừ ở người đã THU (không phải người bấm huỷ); khoản hoàn không chia
theo người. Bảng tách theo tài khoản và người trả tiền ra: ``theo_thu_ngan``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import asyncpg

from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien
from clinicai.services.tai_chinh.doc.tong_dong_tien import gom_theo

_TEN_SQL = """
SELECT s.id::text AS id, s.full_name FROM public.staff s
 WHERE s.id::text = ANY($2::text[])
   AND EXISTS (SELECT 1 FROM public.clinic_membership m
                WHERE m.clinic_id = $1::uuid AND m.staff_id = s.id)
"""


async def ten_nguoi_giu(
    conn: asyncpg.Connection, clinic_id: str, ds: Sequence[SuViecTien]
) -> dict[str, str]:
    """mã nhân viên → tên, của những người đã thu các khoản ``ds``."""
    ma = sorted({s.nguoi_giu for s in ds if s.nguoi_giu})
    return {r["id"]: r["full_name"] for r in await conn.fetch(_TEN_SQL, clinic_id, ma)}


def bang_nguoi_thu(
    ds: Sequence[SuViecTien], ten_nguoi: Mapping[str, str] | None = None
) -> list[dict[str, Any]]:
    """Một dòng mỗi người, nhiều tiền trước. Thuần."""

    def ten(s: SuViecTien) -> str:
        return (ten_nguoi or {}).get(s.nguoi_giu or "") or "Không rõ"

    phieu: dict[str, set[str]] = {}
    for s in ds:
        if s.loai == "THU":
            phieu.setdefault(ten(s), set()).add(s.payment_cycle_id)
    return sorted(
        (
            {
                "ten": n,
                "so_phieu": len(phieu.get(n, ())),
                "thu": o.thu + o.doi,
                "huy": -o.huy,
                "hoan": 0,
                "thuc_thu": o.thuc_thu,
            }
            for n, o in gom_theo((s for s in ds if s.loai != "HOAN"), ten).items()
        ),
        key=lambda d: (-int(str(d["thuc_thu"])), str(d["ten"])),
    )


__all__ = ["bang_nguoi_thu", "ten_nguoi_giu"]
