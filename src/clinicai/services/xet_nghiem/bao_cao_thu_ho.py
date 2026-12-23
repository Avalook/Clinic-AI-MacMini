"""Báo cáo Tiền thu hộ theo khoảng ngày (mẫu "xn thu hộ" của phòng khám, 22/12/2026).

Cùng sổ và cùng luật ngày với tab cũ và báo cáo cuối ngày (``doc_so_theo_ngay``: ngày
ghi nhận / ngày hoàn, dòng hoàn là số âm). Thêm hai thứ mẫu cần: gộp theo tên xét
nghiệm + đơn vị nhận mẫu, và thông tin để đối chiếu với đối tác trên từng dòng.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any

import asyncpg

from clinicai.services.bac_si_ky import sql_join_bac_si_chi_dinh
from clinicai.services.xet_nghiem.thu_ho import doc_so_theo_ngay

_TIEN = ("so_tien", "tien_mat", "chuyen_khoan")

#: Ngày gửi = lúc lấy mẫu còn hiệu lực (một việc chỉ thuộc một ống còn hiệu lực).
_THEM_SQL = f"""
SELECT o.id::text AS id, bscd.full_name AS bac_si, dt.ten AS ten_doi_tac,
       coalesce(p.birth_year, extract(year FROM p.date_of_birth))::int AS nam_sinh,
       (SELECT max(m.lay_luc) FROM public.mau_xet_nghiem_viec mv
          JOIN public.mau_xet_nghiem m
            ON m.id = mv.mau_id AND m.clinic_id = mv.clinic_id
         WHERE mv.clinic_id = o.clinic_id AND mv.service_order_id = o.id
           AND mv.go_luc IS NULL AND m.huy_luc IS NULL) AS gui_mau_luc
  FROM public.service_order o
  {sql_join_bac_si_chi_dinh("o", "bscd")}
  LEFT JOIN public.visit v ON v.visit_id = o.visit_id AND v.clinic_id = o.clinic_id
  LEFT JOIN public.patient p
    ON p.clinic_patient_id = v.clinic_patient_id AND p.clinic_id = v.clinic_id
  LEFT JOIN public.xet_nghiem_viec x
    ON x.service_order_id = o.id AND x.clinic_id = o.clinic_id
  LEFT JOIN public.doi_tac dt ON dt.id = x.doi_tac_id AND dt.clinic_id = o.clinic_id
 WHERE o.clinic_id = $1::uuid AND o.id::text = ANY($2::text[])
"""


def _tong(dong: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    ds = list(dong)
    return {k: sum(d[k] for d in ds) for k in _TIEN}


def theo_xet_nghiem(dong: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Mỗi (tên xét nghiệm, đơn vị nhận mẫu) một dòng. ``so_luong`` = số xét nghiệm có
    khách trả tiền trong kỳ; chỉ định trả hai lần vẫn là một, dòng hoàn chỉ trừ tiền.
    Thuần."""
    nhom: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for d in dong:
        nhom.setdefault((d["ten"] or "", d["ten_doi_tac"] or ""), []).append(d)
    return [
        {
            "ten": ten or None,
            "ten_doi_tac": dt or None,
            "so_luong": len({d["order_id"] for d in ds if d["loai"] == "THU"}),
            **_tong(ds),
        }
        for (ten, dt), ds in sorted(nhom.items())
    ]


async def so_khoang(
    pool: asyncpg.Pool, cid: str, tu: date, den: date, doi_tac_id: str | None = None
) -> dict[str, Any]:
    """Tab "Tiền thu hộ" từ ngày – đến ngày. Có ``doi_tac_id`` ⇒ chỉ khoản của việc đối
    tác ấy, mọi tổng theo đúng lọc."""
    async with (
        pool.acquire() as conn,
        conn.transaction(isolation="repeatable_read", readonly=True),
    ):
        rows = await doc_so_theo_ngay(conn, cid, tu, den, None, None, None)
        if doi_tac_id:
            rows = [r for r in rows if r["doi_tac_id"] == doi_tac_id]
        ids = sorted({r["service_order_id"] for r in rows if r["service_order_id"]})
        them = {r["id"]: r for r in await conn.fetch(_THEM_SQL, cid, ids)}
    dong = [_dong_thu_ho(r, them.get(r["service_order_id"] or "") or {}) for r in rows]
    return {
        "tu": tu,
        "den": den,
        "tong": _tong(dong),
        "theo_xet_nghiem": theo_xet_nghiem(dong),
        "dong": dong,
    }


def _dong_thu_ho(r: Mapping[str, Any], them: Mapping[str, Any]) -> dict[str, Any]:
    giu = ("id", "loai", "hinh_thuc", "ma_giao_dich", "ghi_luc", "ten", "ten_khach")
    gia = r["gia_goi_y"]
    return {
        **{k: r[k] for k in (*giu, "ma_bn", "sdt", "nguoi")},
        **{k: int(r[k] or 0) for k in _TIEN},
        "order_id": r["service_order_id"],
        "gia_goi_y": int(gia) if gia is not None else None,
        **{
            k: them.get(k) for k in ("nam_sinh", "bac_si", "ten_doi_tac", "gui_mau_luc")
        },
    }


__all__ = ["so_khoang", "theo_xet_nghiem"]
