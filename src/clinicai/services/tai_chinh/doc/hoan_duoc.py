"""Hoàn được cho khách bao nhiêu lúc này — số nút hoàn ở quầy và hộp check-out hiện.

Tiền thừa của lượt (``dong_tien_thua``) đếm theo dòng hoá đơn nên không biết khách đã
tiêu một phần bằng ví; hoàn quá số ví còn thì máy chủ chặn (``vi.chan_vi_am``). Vì vậy
nút chỉ mời tới số ví còn, và gửi lại ĐÚNG số ấy khi bấm.
"""

from __future__ import annotations

from typing import Any

import asyncpg

from clinicai.services.tai_chinh.ghi.hoan_vi_mot_phan import cat_theo_so_tien


def cat_theo_vi(dong: list[dict[str, Any]], vi: int | None) -> list[dict[str, Any]]:
    """Các dòng tiền thừa, cắt cho tổng không quá ví còn (None = lượt không gắn khách,
    không có ví để so). Thuần. Cùng phép cắt với lệnh hoàn nên hình thức nút ghi là
    hình thức sẽ chi."""
    if vi is None:
        return dong
    tong = sum(int(d["so_tien"]) for d in dong)
    return cat_theo_so_tien(dong, min(tong, max(vi, 0)))


async def vi_cua_luot(
    conn: asyncpg.Connection, clinic_id: str, visit_id: str
) -> int | None:
    """Ví còn của khách của lượt; None khi lượt không gắn khách."""
    # Nạp muộn: vi → nghia_vu → … → hoan_tien_service → tệp tiền thừa.
    from clinicai.services.tai_chinh.ghi.khach_khong_lam import khach_cua_luot
    from clinicai.services.tai_chinh.vi import vi_kha_dung

    khach = await khach_cua_luot(conn, clinic_id, visit_id)
    return None if khach is None else await vi_kha_dung(conn, clinic_id, khach)


async def dong_hoan_duoc(
    conn: asyncpg.Connection, clinic_id: str, visit_id: str
) -> tuple[list[dict[str, Any]], int]:
    """(các dòng hoàn được lúc này, ``dang_thua`` = tổng tiền thừa chưa trừ phần đã
    tiêu — màn gửi kèm lệnh hoàn để máy chủ biết số có vừa đổi không)."""
    from clinicai.services.tien_thua_service import dong_tien_thua

    dong = (await dong_tien_thua(conn, clinic_id, [visit_id])).get(visit_id, [])
    if not dong:
        return [], 0
    tong = sum(int(d["so_tien"]) for d in dong)
    return cat_theo_vi(dong, await vi_cua_luot(conn, clinic_id, visit_id)), tong


__all__ = ["cat_theo_vi", "dong_hoan_duoc", "vi_cua_luot"]
