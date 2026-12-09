"""Ô nào của lần kiểm kê là số CHÉP mà chưa đếm lại, ô nào đếm lại ra số KHÁC số chép
(`chep_khac` — màn tô vàng "số chép a → b") — Tuyền 08/12, 09/12/2026. Đếm lại ra
đúng số chép là khớp, không tô (09/12: màn từng tô đỏ "đã sửa: 11 → 11").

Tính ra từ lần nguồn (`chep_tu_id`), không lưu cột: số chép mang ``dem_luc`` = giờ
chốt của lần nguồn (`kiem_ke.lan.chep_lan_gan_nhat`); gõ số khác thì ``dem_luc`` đổi
sang lúc gõ (`luu_dem`), gõ lại đúng số cũ thì giữ giờ cũ — vẫn tính là chưa đếm lại.
"""

from __future__ import annotations

from typing import Any

import asyncpg

from clinicai.services.kiem_ca_theo_lo import _gop_tong_dong


async def sua_tong(conn: asyncpg.Connection, nguon: str, pid: str) -> None:
    """Sau `chep_lo_ca_truoc`: dòng vừa chép mà có lô nay đã về kho (không chép) thì
    tổng = các lô còn lại, hết lô thì bỏ dòng — giữ tổng cũ thì hộp chốt báo lệch giả
    (bấm thật 09/12: Vitcofol "đếm 8, sổ 0, lệch +8")."""
    for r in await conn.fetch(
        "SELECT DISTINCT l.drug_catalog_id::text AS t, l.don_vi FROM"
        " public.kiem_ke_ca_dong_lo l JOIN public.drug_batch b ON b.id ="
        " l.drug_batch_id AND b.noi_chua <> 'QUAY' JOIN public.kiem_ke_ca_dong cu"
        " ON cu.kiem_ke_ca_id = l.kiem_ke_ca_id AND cu.drug_catalog_id ="
        " l.drug_catalog_id AND cu.don_vi = l.don_vi JOIN public.kiem_ke_ca_dong moi"
        " ON moi.kiem_ke_ca_id = $2::uuid AND moi.drug_catalog_id = l.drug_catalog_id"
        " AND moi.don_vi = l.don_vi AND moi.dem = cu.dem"
        " WHERE l.kiem_ke_ca_id = $1::uuid",
        nguon,
        pid,
    ):
        await _gop_tong_dong(conn, pid, r["t"], r["don_vi"])


async def danh_dau_chep(
    conn: asyncpg.Connection, phieu: dict[str, Any]
) -> dict[str, Any]:
    """Thêm vào mỗi dòng và mỗi lô của `phieu` (kết quả `_doc_phieu`):
    ``chep_goc`` (số của lần nguồn, None nếu không chép), ``chep_chua_dem`` và
    ``chep_khac`` (đã đếm lại, số khác số chép)."""
    nguon = phieu.get("chep_tu_id")
    if not nguon:
        for d in phieu["dong"]:
            _gan_co_chep(d, None, None)
            for lo in d["lo"]:
                _gan_co_chep(lo, None, None)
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
        _gan_co_chep(d, g, chot_luc)
        for lo in d["lo"]:
            _gan_co_chep(
                lo, goc_lo.get(lo["drug_batch_id"]) if g is not None else None, chot_luc
            )
    return phieu


def _gan_co_chep(o: dict[str, Any], goc: Any, chot_luc: Any) -> None:
    chua = goc is not None and o.get("dem_luc") == chot_luc
    o["chep_goc"] = goc
    o["chep_chua_dem"] = chua
    o["chep_khac"] = goc is not None and not chua and o.get("dem") != goc
