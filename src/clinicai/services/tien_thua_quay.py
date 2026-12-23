"""Khối "Tiền thừa" của từng lượt ở quầy thu, danh sách hoá đơn — gom theo chỉ định.

Tách khỏi ``hoan_tac_service.py`` (22/12/2026, tệp ấy đã quá trần kích thước).
"""

from __future__ import annotations

from typing import Any

import asyncpg

from clinicai.services.tai_chinh.doc.hoan_duoc import cat_theo_vi
from clinicai.services.tien_thua_service import (
    da_bu_cua_cac_luot,
    dong_tien_thua,
    gom_theo_hinh_thuc,
    tru_da_bu,
)


async def tien_thua_cua_luot(
    conn: asyncpg.Connection,
    clinic_id: str,
    visit_ids: list[str],
    *,
    vi: dict[str, int] | None = None,
) -> dict[str, dict[str, Any]]:
    """TIỀN THỪA ở quầy thu: đã thu cho dịch vụ nay đã BỎ chỉ định / không làm.

    Lượt → {"tong", "phieu_cu", "dong": [{order_id, ten, so_tien, ly_do, loai}]}. Số
    đã hoàn (đang làm hoặc xong) và số đã bù nợ cùng lượt được trừ ra; về 0 thì không
    còn dòng. Không động vào phiếu thu. Chỉ đọc.

    ``vi`` (lượt → ví khách còn): quầy có nút hoàn nên không ghi quá số ví còn.
    ``theo_hinh_thuc`` là hình thức sẽ chi khi hoàn đúng ``tong``; ``dang_thua`` màn
    gửi kèm lệnh hoàn (``hoan_vi_mot_phan``).
    """
    if not visit_ids:
        return {}
    out = await _tien_thua_chi_dinh(conn, clinic_id, visit_ids)
    # Dịch vụ khám đã thu rồi bỏ tick (06/10/2026, E7) — cũng là tiền thừa.
    tho = await dong_tien_thua(conn, clinic_id, visit_ids, tru_bu=False)
    for vid, ds in tho.items():
        for d in ds:
            if d["source_type"] != "exam":
                continue
            out.setdefault(vid, {"dong": []})["dong"].append(
                {
                    "order_id": None,
                    "line_id": d["line_id"],
                    "ten": d["ten"],
                    "so_tien": d["so_tien"],
                    "loai": "BO_DICH_VU_KHAM",
                    "ly_do": None,
                }
            )
    da_bu = await da_bu_cua_cac_luot(conn, clinic_id, list(out))
    for vid in list(out):
        ds = tho.get(vid, [])
        # Phần bù lấy ở tiền gửi ví trước (``tru_da_bu``) — khối này không kể dòng ấy.
        gui = sum(int(d["so_tien"]) for d in ds if d["source_type"] == "nap_vi")
        dong = tru_da_bu(out[vid]["dong"], max(da_bu.get(vid, 0) - gui, 0))
        if vi is not None and vid in vi:
            qua = sum(int(d["so_tien"]) for d in dong) - max(vi[vid], 0)
            dong = tru_da_bu(dong, max(qua, 0))
        if not dong:
            del out[vid]
            continue
        con = tru_da_bu(ds, da_bu.get(vid, 0))
        se_hoan = cat_theo_vi(con, sum(int(d["so_tien"]) for d in dong))
        dong = _theo_dong_hoan(out[vid]["dong"], se_hoan) or dong
        out[vid] = {
            "tong": sum(int(d["so_tien"]) for d in dong),
            "phieu_cu": any(d["phieu_cu"] for d in se_hoan),
            "theo_hinh_thuc": gom_theo_hinh_thuc(se_hoan),
            "dang_thua": sum(int(d["so_tien"]) for d in con),
            "dong": dong,
        }
    return out


def _theo_dong_hoan(
    dong: list[dict[str, Any]], se_hoan: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Mỗi dòng hiện ghi đúng số lệnh hoàn sẽ lấy ở dịch vụ ấy (chỉ định gồm cả phụ
    thu; dịch vụ khám theo dòng hoá đơn). Thuần."""
    so: dict[str, int] = {}
    for d in se_hoan:
        khoa = d["order_id"] or d["line_id"]
        so[khoa] = so.get(khoa, 0) + int(d["so_tien"])
    return [
        {**d, "so_tien": so[khoa]}
        for d in dong
        if (khoa := d["order_id"] or d["line_id"]) in so
    ]


async def _tien_thua_chi_dinh(
    conn: asyncpg.Connection, clinic_id: str, visit_ids: list[str]
) -> dict[str, dict[str, Any]]:
    # Nạp muộn: ``hoan_tac_service`` → … → ``payment_service`` → tệp tiền thừa.
    from clinicai.services.hoan_tac_service import tien_da_thu_cua_chi_dinh

    don = await conn.fetch(
        """
        SELECT o.id::text AS id, o.visit_id::text AS visit_id, o.service_name,
               o.exec_status, o.cancel_reason, o.not_performed_reason,
               lieu_trinh_giu_tien_cua_chi_dinh(o.clinic_id, o.id) IS NOT NULL
                   AS lieu_trinh_giu
          FROM service_order o
         WHERE o.clinic_id = $1::uuid AND o.visit_id::text = ANY($2::text[])
           AND o.exec_status IN ('cancelled', 'not_performed')
         ORDER BY o.updated_at, o.id
        """,
        clinic_id,
        visit_ids,
    )
    if not don:
        return {}
    # Buổi lẻ đã thu của liệu trình rồi huỷ: tiền GIỮ TRONG GÓI (Tuyền chốt
    # 31/10/2026) — không phải tiền thừa; món kèm (phụ thu) vẫn là tiền thừa.
    tien = await tien_da_thu_cua_chi_dinh(
        conn,
        clinic_id,
        [r["id"] for r in don],
        chi_mon_kem=[r["id"] for r in don if r["lieu_trinh_giu"]],
    )
    out: dict[str, dict[str, Any]] = {}
    for r in don:
        t = tien.get(r["id"])
        con = t["da_thu"] - t["da_hoan"] if t else 0
        if con <= 0:
            continue
        huy = r["exec_status"] == "cancelled"
        out.setdefault(r["visit_id"], {"dong": []})["dong"].append(
            {
                "order_id": r["id"],
                "ten": r["service_name"],
                "so_tien": con,
                "loai": "BO_CHI_DINH" if huy else "KHONG_LAM",
                "ly_do": (r["cancel_reason"] if huy else r["not_performed_reason"]),
            }
        )
    return out


__all__ = ["tien_thua_cua_luot"]
