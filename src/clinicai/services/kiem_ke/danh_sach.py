"""Danh sách phiếu kiểm kê của màn, xếp thành LẦN (08/12/2026).

Màn chỉ hiển thị: máy chủ tính sẵn phiếu thuộc lần nào (`goc_id`), lần thứ mấy trong
ngày, nhãn "Đầu ngày" / "Cuối ngày", và cách thêm bản sửa (`cach_sua`).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.services import kiem_ke_ca_service as kk
from clinicai.services.kiem_ke.lan import cach_sua


def _nhan_dau_cuoi_ngay(thu: int, tong: int) -> str | None:
    if tong == 1:
        return "Đầu và cuối ngày"  # Q1: một lần thì vừa đầu vừa cuối
    if thu == 1:
        return "Đầu ngày"
    return "Cuối ngày" if thu == tong else None


def xep_lan(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Hàm thuần. Một LẦN = phiếu gốc KIEM_KE đã chốt; thứ tự trong ngày theo giờ chốt
    của gốc (bản sửa không đổi thứ tự). Phiếu cũ DAU / CUOI / DOT_XUAT và nháp: không
    có số lần. `goc_id` gom bản sửa vào đúng lần của nó."""
    theo_id = {r["id"]: r for r in rows}
    for r in rows:
        g = r
        for _ in range(len(rows)):  # chuỗi bản sửa luôn hữu hạn; vòng chặn dữ liệu hỏng
            if g["phieu_truoc_id"] not in theo_id:
                break
            g = theo_id[g["phieu_truoc_id"]]
        r["goc_id"] = g["phieu_truoc_id"] or g["id"]
    theo_ngay: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if (
            r["loai"] == "KIEM_KE"
            and r["phieu_truoc_id"] is None
            and r["trang_thai"] == "CHOT"
        ):
            theo_ngay[r["ngay"]].append(r)
    so: dict[str, tuple[int, str | None]] = {}
    for lan in theo_ngay.values():
        lan.sort(key=lambda r: r["chot_luc"])
        for i, r in enumerate(lan, 1):
            so[r["id"]] = (i, _nhan_dau_cuoi_ngay(i, len(lan)))
    for r in rows:
        r["lan_thu"], r["nhan_lan"] = so.get(r["goc_id"], (None, None))
    return rows


async def danh_sach_lan(
    pool: asyncpg.Pool, *, identity: StaffIdentity, ngay: Any = None
) -> list[dict[str, Any]]:
    rows = xep_lan(await kk.danh_sach(pool, identity=identity, ngay=ngay))
    async with pool.acquire() as conn:
        for r in rows:
            cuoi = r["trang_thai"] == "CHOT" and r["phieu_sau_id"] is None
            r["cach_sua"] = await cach_sua(conn, identity, r) if cuoi else None
    return rows
