"""Khách còn nợ gì khi về — tính cho NHIỀU lượt một lần (25/12/2026).

Màn Check-out hỏi câu này cho từng khách trong danh sách: ~15 câu SQL × 67 khách =
1.008 câu mỗi lần mở (đo trên bản dữ liệu 24/12; prod tối ấy nửa số lần mở quá 1,1
giây). Ở đây mỗi bước một câu SQL cho cả danh sách. Luật không đổi và không có bản
thứ hai: ``cong_no_service.no_khi_ve`` (một lượt) gọi thẳng hàm này.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

import asyncpg

from clinicai.services.bill_service import HoaDon, hoa_don_con_no_lo
from clinicai.services.cong_no_service import (
    DICH_VU,
    THUOC,
    NoKhiVe,
    loc_no_dich_vu,
    loc_no_thuoc,
)
from clinicai.services.moc_kham_xong import kham_xong_sql
from clinicai.services.thuoc.hoa_don_thuoc import hoa_don_thuoc_lo
from clinicai.services.tien_thua_service import (
    dong_tien_thua,
    giu_lai_dang_co,
    tom_tat_khi_ve,
)

#: Chỉ định đã/đang làm — khách đã nhận dịch vụ (không tính đã huỷ / không làm).
_DA_LAM_SQL = """
SELECT o.visit_id::text AS visit_id, o.id::text AS id, o.selection_status
  FROM public.service_order o
 WHERE o.clinic_id = $1::uuid AND o.visit_id = ANY($2::uuid[])
   AND o.exec_status IN ('in_progress', 'performed')
   AND coalesce(o.execution_status, 'PENDING')
       IN ('PENDING', 'IN_PROGRESS', 'COMPLETED')
   AND o.selection_status IN ('SELECTED', 'PENDING')
"""

#: Dòng thuốc quầy đã ghi khách mua / đã cấp mà chưa có lần thu nào giữ phủ.
_THUOC_CHUA_THU_SQL = """
SELECT r.visit_id::text AS visit_id, r.id::text AS id
  FROM public.prescription r
 WHERE r.clinic_id = $1::uuid AND r.visit_id = ANY($2::uuid[])
   AND r.removed_at IS NULL
   AND r.refusal_reason IS NULL
   AND (coalesce(r.purchased_qty, 0) > 0 OR coalesce(r.dispensed_qty, 0) > 0)
   AND NOT EXISTS (
       SELECT 1 FROM public.payment_bill_line bl
         JOIN public.payment_cycle c
           ON c.clinic_id = bl.clinic_id AND c.payment_cycle_id = bl.payment_cycle_id
        WHERE bl.clinic_id = r.clinic_id
          AND bl.source_type = 'prescription' AND bl.source_id = r.id::text
          AND c.status IN ('PENDING_VERIFICATION', 'PAID'))
   -- Lần thu thuốc ĐỜI CŨ không có dòng hoá đơn: không truy được dòng nào đã
   -- trả — không đoán thành nợ (đối soát tài chính lo).
   AND NOT EXISTS (
       SELECT 1 FROM public.payment_cycle c
        WHERE c.clinic_id = r.clinic_id AND c.visit_id = r.visit_id
          AND c.kind = 'thuoc' AND c.status IN ('PENDING_VERIFICATION', 'PAID')
          AND NOT EXISTS (
              SELECT 1 FROM public.payment_bill_line bl
               WHERE bl.clinic_id = c.clinic_id
                 AND bl.payment_cycle_id = c.payment_cycle_id))
"""

#: Quầy thu DỊCH VỤ nhận lượt này chưa — cùng điều kiện danh sách quầy
#: (`cashier_board_service`) và lệnh thu (`_kiem_luot_thu`): đã khám xong, hoặc
#: đã có chỉ định. Chưa → nút "Thu ngay" không dẫn vào ngõ cụt; chỉ còn Ghi nợ.
_QUAY_NHAN_DV_SQL = (
    """
SELECT v.visit_id::text AS visit_id, ("""
    + kham_xong_sql("v")
    + """
        OR EXISTS (SELECT 1 FROM public.service_order o
                    WHERE o.clinic_id = v.clinic_id AND o.visit_id = v.visit_id
                      AND o.selection_status IS NOT NULL
                      AND o.exec_status NOT IN ('draft', 'cancelled'))) AS nhan
  FROM public.visit v
 WHERE v.clinic_id = $1::uuid AND v.visit_id = ANY($2::uuid[])
"""
)

_GHI_NO_MO_SQL = """
SELECT n.visit_id::text AS visit_id, n.id::text AS id, n.so_tien, n.ly_do,
       n.ghi_luc, n.dong, s.full_name AS nguoi_ghi
  FROM public.cong_no n
  LEFT JOIN public.staff s ON s.id = n.ghi_boi
 WHERE n.clinic_id = $1::uuid AND n.visit_id = ANY($2::uuid[])
   AND n.trang_thai = 'CHUA_THU'
"""


async def _theo_luot(
    conn: asyncpg.Connection, sql: str, clinic_id: str, vids: Sequence[str]
) -> dict[str, list[Any]]:
    """Chạy ``sql`` một lần cho mọi lượt, gom dòng theo lượt."""
    out: dict[str, list[Any]] = {v: [] for v in vids}
    goc = {v.lower(): v for v in vids}  # Postgres trả uuid chữ thường
    for r in await conn.fetch(sql, clinic_id, list(vids)) if vids else ():
        out[goc[r["visit_id"]]].append(r)
    return out


async def no_khi_ve_lo(
    conn: asyncpg.Connection,
    *,
    clinic_id: str,
    visit_ids: Sequence[str],
    hd_dich_vu: Mapping[str, HoaDon] | None = None,
    hd_thuoc: Mapping[str, HoaDon] | None = None,
) -> dict[str, NoKhiVe]:
    """``{visit_id: NoKhiVe}`` cho mọi lượt trong ``visit_ids``.

    ``hd_dich_vu`` / ``hd_thuoc``: hoá đơn nơi gọi đã dựng (không
    ``coi_nhu_chon``) — dùng lại, trừ lượt có chỉ định đã làm mà khách chưa chốt.
    """
    vids = list(dict.fromkeys(str(v) for v in visit_ids))
    da_lam = await _theo_luot(conn, _DA_LAM_SQL, clinic_id, vids)
    chua_chot = {
        v: [r["id"] for r in da_lam[v] if r["selection_status"] == "PENDING"]
        for v in vids
    }
    dv = dict(hd_dich_vu or {})
    dv.update(
        await hoa_don_con_no_lo(
            conn,
            clinic_id=clinic_id,
            visit_ids=[v for v in vids if v not in dv or chua_chot[v]],
            coi_nhu_chon=chua_chot,
        )
    )
    chua_thu = await _theo_luot(conn, _THUOC_CHUA_THU_SQL, clinic_id, vids)
    thuoc = dict(hd_thuoc or {})
    thuoc.update(
        await hoa_don_thuoc_lo(
            conn,
            clinic_id=clinic_id,
            visit_ids=[v for v in vids if chua_thu[v] and v not in thuoc],
        )
    )

    ra: dict[str, NoKhiVe] = {}
    for v in vids:
        dong = loc_no_dich_vu(dv[v], [r["id"] for r in da_lam[v]])
        if chua_thu[v]:
            dong.extend(loc_no_thuoc(thuoc[vids[0]],[r["id"] for r in chua_thu[v]]))
        ra[v] = NoKhiVe(visit_id=v, dong=dong)

    no_dv = [v for v in vids if DICH_VU in ra[v].loai_co_no()]
    quay_nhan = await _theo_luot(conn, _QUAY_NHAN_DV_SQL, clinic_id, no_dv)
    ghi = await _theo_luot(conn, _GHI_NO_MO_SQL, clinic_id, vids)
    for v, no in ra.items():
        if v in quay_nhan:
            no.thu_ngay[DICH_VU] = any(r["nhan"] for r in quay_nhan[v])
        if THUOC in no.loai_co_no():
            # Dòng thuốc nợ là dòng của đơn còn hiệu lực → quầy thuốc nhận.
            no.thu_ngay[THUOC] = True
        if ghi[v]:
            g = {k: x for k, x in dict(ghi[v][0]).items() if k != "visit_id"}
            if isinstance(g.get("dong"), str):
                g["dong"] = json.loads(g["dong"])
            no.ghi_no = g
    return ra


async def gan_trang_thai_tien(
    conn: asyncpg.Connection, clinic_id: str, rows: Sequence[Any]
) -> list[dict[str, Any]]:
    """Gắn trạng thái còn nợ từ hoá đơn máy chủ cho từng lượt của màn Check-out.

    Không suy từ việc đã từng có phiếu thu: một lượt 0đ có thể không có phiếu,
    còn lượt đã thu có thể vừa phát sinh dịch vụ mới.
    """
    ds = [dict(r) for r in rows]
    co_luot = [d for d in ds if d.get("visit_id") is not None]
    vids = [str(d["visit_id"]) for d in co_luot]
    can_thuoc = {
        str(d["visit_id"])
        for d in co_luot
        if d.get("has_drug") and not d.get("paid_drug")
    }
    hd_dv = await hoa_don_con_no_lo(conn, clinic_id=clinic_id, visit_ids=vids)
    hd_thuoc = await hoa_don_thuoc_lo(
        conn, clinic_id=clinic_id, visit_ids=sorted(can_thuoc)
    )
    no = await no_khi_ve_lo(
        conn,
        clinic_id=clinic_id,
        visit_ids=vids,
        hd_dich_vu=hd_dv,
        hd_thuoc=hd_thuoc,
    )
    thua = await dong_tien_thua(conn, clinic_id, vids)
    giu = await giu_lai_dang_co(conn, clinic_id, vids)

    for d in ds:
        d["doi_tac_tu_thu"] = False
        d["con_no_dich_vu"] = False
        d["con_no_thuoc"] = False
    for v, d in zip(vids, co_luot, strict=True):
        d["doi_tac_tu_thu"] = hd_dv[v].chi_doi_tac_thu
        d["con_no_dich_vu"] = bool(hd_dv[v].van_de or hd_dv[v].tong > 0)
        # NỢ KHI VỀ (01/10/2026) — khoản đã làm/đã mua mà chưa thu: CHẶN
        # check-out (không vượt bằng lý do) trừ khi đã ghi nợ phủ đủ.
        nkv = no[v].cho_api()
        # TIỀN THỪA (Tuyền chốt 06/10/2026, E2a): còn tiền thừa chưa hoàn / chưa
        # "giữ lại" (kèm lý do) → chặn check-out, nhưng hai lối qua ngay trong
        # hộp. `chan` gộp cả hai để mọi nút Check-out khoá đúng; `chan_no` giữ
        # nghĩa cũ (chỉ nợ).
        tt = tom_tat_khi_ve(thua.get(v, []), giu.get(v))
        nkv["chan_no"] = bool(nkv.get("chan"))
        nkv["tien_thua"] = tt
        nkv["chan"] = bool(nkv.get("chan")) or bool(tt["chan"])
        d["no_khi_ve"] = nkv
        if v in can_thuoc:
            d["con_no_thuoc"] = bool(hd_thuoc[v].van_de or hd_thuoc[v].tong > 0)
    return ds
