"""Chỉnh số CÒN PHẢI THU của hoá đơn dịch vụ (quầy, check-out, công nợ đều đọc).

1. Cấn phí khám đã thu (M6 — "tick thay", khách chỉ trả chênh): phí khám mặc định
   đã thu rồi BS tick dịch vụ khám thì phần đã thu trừ vào dòng khám còn phải thu.
   Phần thu thừa (dịch vụ tick rẻ hơn) do sổ nghĩa vụ đưa vào ví (``gia_tri.py``).
2. Nợ quản lý đã xoá (M14): không đòi lại đúng các dòng đã xoá. Sổ doanh thu vẫn
   đọc giá gốc qua ``HoaDon.truoc_xoa`` — xoá nợ không bớt doanh thu đã ghi nhận.

Dòng trừ hết thì không còn trên hoá đơn. Không ghi gì, không đụng phiếu đã thu.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from decimal import Decimal
from typing import TYPE_CHECKING, Any

import asyncpg

from clinicai.services.tai_chinh.thu_mot_phan import (
    thay_dong_tra_not,
    them_phan_thieu,
)

if TYPE_CHECKING:  # bill_service gọi module này — không import ngược lúc chạy
    from clinicai.services.bill_service import DongHoaDon, HoaDon

#: Dòng khám phòng khám đang giữ: đơn giá lúc thu + tiền còn giữ (trừ đã hoàn).
#: Dòng trả nốt không cộng đơn giá lần hai (giá đã nằm ở dòng gốc).
_DA_THU_SQL = """
SELECT bl.source_id,
       coalesce(sum(bl.unit_price * bl.quantity) FILTER (WHERE bl.tra_cho IS NULL), 0)
           AS gia_thu,
       sum(bl.line_total - coalesce((
           SELECT sum(rl.amount)
             FROM public.payment_refund_line rl
             JOIN public.payment_refund r
               ON r.clinic_id = rl.clinic_id AND r.refund_id = rl.refund_id
            WHERE rl.clinic_id = bl.clinic_id AND rl.payment_bill_line_id = bl.id
              AND r.status IN ('PENDING', 'COMPLETED')), 0)) AS con
  FROM public.payment_bill_line bl
  JOIN public.payment_cycle c
    ON c.clinic_id = bl.clinic_id AND c.payment_cycle_id = bl.payment_cycle_id
 WHERE bl.clinic_id = $1::uuid AND bl.visit_id::text = ANY($2::text[])
   AND bl.source_type = 'exam' AND bl.billing_owner = 'CLINIC'
   AND c.status IN ('PENDING_VERIFICATION', 'PAID')
   -- $3: lần thu đang dựng lại theo ảnh chụp — không tính là tiền trả trước đó.
   AND ($3::uuid IS NULL OR c.payment_cycle_id <> $3::uuid)
 GROUP BY bl.source_id
"""


def tru_phi_kham(
    visit_id: str,
    dong: list[DongHoaDon],
    chon: list[Mapping[str, Any]],
    da_thu: Mapping[str, tuple[int, int]],
) -> tuple[list[DongHoaDon], int]:
    """(dòng hoá đơn sau khi cấn, số đã cấn). Thuần. ``chon``: dịch vụ khám đang
    tick; ``da_thu``: nguồn khám → (đơn giá lúc thu, tiền còn giữ)."""
    mac_dinh = f"exam-{visit_id}"
    con = da_thu.get(mac_dinh, (0, 0))[1]
    con_phai_thu = {d.source_id for d in dong if d.source_type == "exam"}
    # Dịch vụ tick đã rời hoá đơn (đã thu chênh, hoặc đã nằm trong phiếu khám gộp
    # cũ) thì đã ăn một phần số mặc định.
    for c in chon:
        nguon = f"{mac_dinh}-{c['source_id']}"
        if nguon not in con_phai_thu and c.get("gia"):
            con -= max(int(c["gia"][0]) - da_thu.get(nguon, (0, 0))[0], 0)
    ra: list[DongHoaDon] = []
    da_can = 0
    for d in dong:
        cat = 0
        if d.source_type == "exam" and d.source_id.startswith(f"{mac_dinh}-selected-"):
            cat = max(min(con, int(d.thanh_tien or 0)), 0)
        if not cat:
            ra.append(d)
            continue
        con -= cat
        da_can += cat
        moi = Decimal(int(d.thanh_tien or 0) - cat)
        if moi:
            ra.append(dataclasses.replace(d, don_gia=moi, thanh_tien=moi))
    return ra, da_can


#: Dòng nợ đã xoá còn hiệu lực (chưa khôi phục), cộng theo nguồn.
_DA_XOA_SQL = """
SELECT x.visit_id::text AS visit_id, d.nguon_loai, d.nguon_id,
       sum(d.so_tien) AS so_tien
  FROM public.xoa_no x
 CROSS JOIN LATERAL jsonb_to_recordset(x.dong)
       AS d(nguon_loai text, nguon_id text, so_tien numeric)
 WHERE x.clinic_id = $1::uuid AND x.visit_id::text = ANY($2::text[])
   AND x.khoi_phuc_luc IS NULL
 GROUP BY x.visit_id, d.nguon_loai, d.nguon_id
"""


async def tru_xoa_no(
    conn: asyncpg.Connection, clinic_id: str, hoa_don: Mapping[str, HoaDon]
) -> None:
    """Trừ tại chỗ phần nợ đã xoá khỏi dòng cùng nguồn; nhớ giá trước khi trừ."""
    can = [v for v, hd in hoa_don.items() if hd.dong]
    if not can:
        return
    xoa: dict[str, dict[tuple[str, str], int]] = {}
    for r in await conn.fetch(_DA_XOA_SQL, clinic_id, can):
        xoa.setdefault(r["visit_id"], {})[(r["nguon_loai"], r["nguon_id"])] = int(
            r["so_tien"]
        )
    for v, theo_nguon in xoa.items():
        hd, da_tru, ra = hoa_don[v], 0, []
        for d in hd.dong:
            k = (d.source_type, d.source_id)
            goc = int(d.thanh_tien or 0)
            cat = min(theo_nguon.get(k, 0), goc)
            if cat <= 0:
                ra.append(d)
                continue
            hd.truoc_xoa[k] = goc
            da_tru += cat
            if goc > cat:
                moi = Decimal(goc - cat)
                # một dòng một món từ đây: số còn phải thu không chia theo số lượng
                ra.append(
                    dataclasses.replace(
                        d, so_luong=Decimal(1), don_gia=moi, thanh_tien=moi
                    )
                )
        hd.dong = ra
        if da_tru:
            so = f"{da_tru:,}".replace(",", ".")
            hd.canh_bao.append(f"Quản lý đã xoá nợ {so}đ — không thu")


async def chinh_hoa_don(
    conn: asyncpg.Connection,
    clinic_id: str,
    hoa_don: Mapping[str, HoaDon],
    kham: Mapping[str, Mapping[str, Any] | None],
) -> None:
    """Một cửa cho hoá đơn còn nợ: cấn phí khám, thêm phần thiếu của lần thu trước
    (thu một phần), trừ nợ đã xoá sau cùng."""
    await can_phi_kham(conn, clinic_id, hoa_don, kham)
    await them_phan_thieu(conn, clinic_id, hoa_don)
    await tru_xoa_no(conn, clinic_id, hoa_don)


async def can_phi_kham(
    conn: asyncpg.Connection,
    clinic_id: str,
    hoa_don: Mapping[str, HoaDon],
    kham: Mapping[str, Mapping[str, Any] | None],
    tru_lan_thu: str | None = None,
) -> None:
    """Cấn tại chỗ cho các lượt vừa có dịch vụ khám tick còn phải thu."""
    can = [
        v
        for v, hd in hoa_don.items()
        if (kham.get(v) or {}).get("dong_chon")
        and any(d.source_type == "exam" for d in hd.dong)
    ]
    if not can:
        return
    da_thu = {
        str(r["source_id"]): (int(r["gia_thu"] or 0), int(r["con"] or 0))
        for r in await conn.fetch(_DA_THU_SQL, clinic_id, can, tru_lan_thu)
    }
    for v in can:
        if f"exam-{v}" not in da_thu:
            continue
        chon = list((kham.get(v) or {})["dong_chon"])
        hoa_don[v].dong, da_can = tru_phi_kham(v, hoa_don[v].dong, chon, da_thu)
        if da_can:
            so = f"{da_can:,}".replace(",", ".")
            hoa_don[v].canh_bao.append(f"Đã trừ {so}đ tiền khám khách trả trước đó")


async def chinh_theo_anh_chup(
    conn: asyncpg.Connection,
    clinic_id: str,
    hd: HoaDon,
    kham: Mapping[str, Any] | None,
    cycle_id: str,
) -> HoaDon:
    """Như ``chinh_hoa_don`` nhưng cho hoá đơn dựng lại lúc xác minh chuyển khoản:
    chỉ tính tiền khám trả ở lần thu KHÁC và dịch vụ khám đã tick lúc lập phiếu.
    Bỏ bước này thì phiếu có trừ tiền khám luôn bị báo "hoá đơn đã đổi"."""
    hd = await thay_dong_tra_not(conn, clinic_id, cycle_id, hd)
    tra_not = [d for d in hd.dong if d.tra_cho is not None]
    hd.dong = [d for d in hd.dong if d.tra_cho is None]
    if (kham or {}).get("dong_chon"):
        luc_lap = {
            f"selected-{r['id']}"
            for r in await conn.fetch(
                "SELECT k.service_price_id::text AS id FROM public.luot_phi_kham k"
                "  JOIN public.payment_cycle c ON c.clinic_id = k.clinic_id"
                "   AND c.visit_id = k.visit_id"
                " WHERE k.clinic_id = $1::uuid AND c.payment_cycle_id = $2::uuid"
                "   AND k.bo_luc IS NULL AND k.chon_luc <= c.created_at",
                clinic_id,
                cycle_id,
            )
        }
        chon = [c for c in (kham or {})["dong_chon"] if c["source_id"] in luc_lap]
        v = hd.visit_id
        await can_phi_kham(conn, clinic_id, {v: hd}, {v: {"dong_chon": chon}}, cycle_id)
    hd.dong += tra_not
    await tru_xoa_no(conn, clinic_id, {hd.visit_id: hd})
    return hd


__all__ = [
    "can_phi_kham",
    "chinh_hoa_don",
    "chinh_theo_anh_chup",
    "tru_phi_kham",
    "tru_xoa_no",
]
