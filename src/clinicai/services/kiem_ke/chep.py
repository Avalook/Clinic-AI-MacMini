"""Ô nào của lần kiểm kê là số CHÉP mà chưa đếm lại (màn tô xanh), ô nào đã gõ khác
số chép (tô đỏ "đã sửa: a → b") — Tuyền 08/12/2026.

Tính ra từ lần nguồn (`chep_tu_id`), không lưu cột: số chép mang ``dem_luc`` = giờ
chốt của lần nguồn (`kiem_ke.lan.chep_lan_gan_nhat`); gõ số khác thì ``dem_luc`` đổi
sang lúc gõ (`luu_dem`), gõ lại đúng số cũ thì giữ giờ cũ — vẫn tính là chưa đếm lại.
"""

from __future__ import annotations

from typing import Any

import asyncpg


async def danh_dau_chep(
    conn: asyncpg.Connection, phieu: dict[str, Any]
) -> dict[str, Any]:
    """Thêm vào mỗi dòng và mỗi lô của `phieu` (kết quả `_doc_phieu`):
    ``chep_goc`` (số của lần nguồn, None nếu không chép) và ``chep_chua_dem``."""
    nguon = phieu.get("chep_tu_id")
    if not nguon:
        for d in phieu["dong"]:
            d["chep_goc"], d["chep_chua_dem"] = None, False
            for lo in d["lo"]:
                lo["chep_goc"], lo["chep_chua_dem"] = None, False
        return phieu
    chot_luc = await conn.fetchval(
        "SELECT chot_luc FROM public.kiem_ke_ca WHERE id = $1::uuid", nguon
    )
    goc = {
        (r["thuoc"], r["don_vi"]): r["dem"]
        for r in await conn.fetch(
            "SELECT drug_catalog_id::text AS thuoc, don_vi, dem"
            " FROM public.kiem_ke_ca_dong WHERE kiem_ke_ca_id = $1::uuid",
            nguon,
        )
    }
    goc_lo = {
        r["lo"]: r["dem"]
        for r in await conn.fetch(
            "SELECT drug_batch_id::text AS lo, dem FROM public.kiem_ke_ca_dong_lo"
            " WHERE kiem_ke_ca_id = $1::uuid",
            nguon,
        )
    }
    for d in phieu["dong"]:
        g = goc.get((d["drug_catalog_id"], d["don_vi"]))
        d["chep_goc"] = g
        d["chep_chua_dem"] = g is not None and d.get("dem_luc") == chot_luc
        for lo in d["lo"]:
            gl = goc_lo.get(lo["drug_batch_id"]) if g is not None else None
            lo["chep_goc"] = gl
            lo["chep_chua_dem"] = gl is not None and lo.get("dem_luc") == chot_luc
    return phieu
