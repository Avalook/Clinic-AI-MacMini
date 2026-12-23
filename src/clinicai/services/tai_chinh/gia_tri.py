"""Giá trị ghi nhận HIỆN TẠI của từng nguồn doanh thu — một luật (kế hoạch mục 4.4).

- Chỉ định, phụ thu kèm: có giá trị khi chỉ định LÀM XONG (``execution_status``).
  Đã thu: Σ dòng còn hiệu lực − đã hoàn. Chưa thu: giá lúc làm xong
  (``service_order.gia_luc_xong``) — sửa bảng giá không đổi việc đã làm.
- Buổi liệu trình: khi buổi làm xong, bằng đơn giá chốt của liệu trình (trừ khi buổi
  được thu lẻ — khi đó như chỉ định).
- Phí khám (M1): khi lượt có phiên khám hoàn tất (phiên tư vấn bàn giao không tính).
- Thuốc, vật tư (T1, M3): khi đã thu. Σ dòng còn hiệu lực − hoàn − khách trả thuốc.
- Dòng đối tác tự thu: không bao giờ.

"Còn hiệu lực" = lần thu PAID hoặc đang chờ xác minh CK (sổ công nợ cũng coi là đã
trả, ``cong_no_service.py:81``). "Đã hoàn" = phiếu hoàn PENDING hoặc COMPLETED.

Đọc trạng thái BÂY GIỜ; sổ ghi phần chênh so với dòng cuối, nên làm xong trước thu
sau có giảm giá (M2) tự ra: ngày làm xong giá niêm yết, ngày thu dòng GIAM_TRU.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import asyncpg

from clinicai.services.bill_service import HoaDon, hoa_don_con_no_lo
from clinicai.services.tai_chinh.thu_mot_phan import NAP_VI, con_thieu_theo_nguon

#: Khoá một nguồn: đúng cặp ``payment_bill_line.source_type / source_id``.
Nguon = tuple[str, str]

NHOM_THEO_NGUON = {
    "service_order": "DICH_VU",
    "phu_thu": "DICH_VU",
    "exam": "KHAM",
    "prescription": "THUOC",
    "vat_tu": "VAT_TU",
    NAP_VI: "DICH_VU",  # tiền khách gửi vào ví: không bao giờ ghi nhận doanh thu
}
_GIA_NIEM_YET = ("service_order", "phu_thu", "exam")


@dataclasses.dataclass(frozen=True)
class DongNguon:
    """Sự việc của một nguồn, đủ để tính giá trị — chưa kết luận."""

    nguon_loai: str
    nguon_id: str
    visit_id: str
    nhom: str
    #: điều kiện ghi nhận đã đúng chưa (làm xong / khám xong / đã thu)
    ghi_nhan: bool
    #: có dòng ở lần thu còn hiệu lực
    da_thu: bool = False
    #: Σ line_total còn hiệu lực − đã hoàn − khách trả thuốc
    tien_thu: int = 0
    #: phần các lần thu còn THIẾU (thu một phần): khách chưa trả nhưng dịch vụ vẫn
    #: đáng giá đủ — trả thiếu không bớt doanh thu (AC03)
    con_thieu: int = 0
    #: đơn giá × số lượng ở lần thu gần nhất (kể cả đã huỷ) — giá dự phòng
    gia_cu: int | None = None
    #: đơn giá chốt, nếu là buổi liệu trình
    gia_lieu_trinh: int | None = None
    # ── sự việc cho sổ nghĩa vụ (chặng 3), doanh thu không dùng ──
    #: việc không làm nữa (bỏ / không làm / bỏ tick dịch vụ khám) → tiền đã trả về ví
    bo: bool = False
    #: Σ line_total còn hiệu lực − đã hoàn (chờ + xong): tiền phòng khám đang giữ
    giu: int = 0
    #: phiếu hoàn đang chờ chi của nguồn này
    cho_hoan: int = 0
    #: phần ``giu`` nằm ở lần thu CHUYỂN KHOẢN đang chờ xác minh — tiền chưa về,
    #: không được thành ví (cùng luật quầy ``dong_tien_thua``)
    cho_ck: int = 0
    #: liệu trình mà tiền trả trước trả cho buổi này (buổi ``tra_truoc``)
    goi_tra_truoc: str | None = None
    #: buổi lẻ đã thu rồi huỷ: tiền GIỮ TRONG GÓI (``lieu_trinh_dong_giu``) — phần
    #: gói tính số tiền này, phần lượt không
    giu_trong_goi: bool = False
    #: trần giá trị của phí khám mặc định khi tick dịch vụ khám SAU lúc thu (M6)
    tran: int | None = None


def gia_tri(d: DongNguon, niem_yet: int | None) -> int:
    """Giá trị ghi nhận (VND, ≥ 0). ``niem_yet``: giá trong hoá đơn tính lại."""
    if not d.ghi_nhan:
        return 0
    if d.da_thu:
        thu = max(d.tien_thu + d.con_thieu, 0)
        # M6: phí khám mặc định chỉ còn đáng bằng dịch vụ khám tick sau nó.
        return thu if d.tran is None else min(thu, d.tran)
    if d.gia_lieu_trinh is not None:
        return d.gia_lieu_trinh
    if d.nguon_loai not in _GIA_NIEM_YET:
        return 0
    gia = niem_yet if niem_yet is not None else d.gia_cu
    return max(gia or 0, 0)


#: Chỉ định + phụ thu đang thuộc các lượt, cờ làm xong, đơn giá chốt nếu là buổi.
_VIEC_SQL = """
WITH don AS (
    SELECT o.id, o.clinic_id, o.visit_id, o.execution_status = 'COMPLETED' AS xong,
           o.exec_status IN ('cancelled', 'not_performed') AS chet
      FROM public.service_order o
     WHERE o.clinic_id = $1::uuid AND o.visit_id::text = ANY($2::text[])
)
-- "bỏ" theo đúng luật tiền thừa (tien_thua_service._DONG_THUA_SQL): buổi lẻ đã thu
-- của liệu trình rồi huỷ thì tiền GIỮ TRONG GÓI, không về ví.
SELECT 'service_order' AS loai, d.id::text AS id, d.visit_id::text AS visit_id,
       d.xong, CASE WHEN b.tra_truoc THEN (
           -- theo số tiền thật đã trả cho buổi ấy (gói có giảm giá)
           SELECT gb.gia FROM public.lieu_trinh_gia_buoi(d.clinic_id, lt.id) gb
            WHERE gb.order_id = d.id) ELSE lt.don_gia END AS gia_lt,
       d.chet AND g.lt_id IS NULL AS bo, g.lt_id IS NOT NULL AS giu_goi,
       CASE WHEN b.tra_truoc THEN b.lieu_trinh_id::text END AS goi
  FROM don d
  CROSS JOIN LATERAL (
       SELECT CASE WHEN d.chet
                   THEN public.lieu_trinh_giu_tien_cua_chi_dinh(d.clinic_id, d.id)
              END AS lt_id) g
  LEFT JOIN public.lieu_trinh_buoi b
    ON b.clinic_id = d.clinic_id AND b.service_order_id = d.id AND b.go_luc IS NULL
  LEFT JOIN public.lieu_trinh lt
    ON lt.clinic_id = d.clinic_id AND lt.id = b.lieu_trinh_id
UNION ALL
SELECT 'phu_thu', p.id::text, d.visit_id::text, d.xong AND p.bo_luc IS NULL, NULL,
       d.chet OR p.bo_luc IS NOT NULL, false, NULL
  FROM public.luot_phu_thu p
  JOIN don d ON d.id = p.service_order_id
 WHERE p.clinic_id = $1::uuid
"""

#: Tiền theo nguồn của các lượt (dòng hoá đơn phòng khám thu).
_TIEN_SQL = """
WITH dong AS (
    SELECT bl.source_type, bl.source_id, bl.visit_id, bl.line_total,
           bl.unit_price * bl.quantity AS gia, pc.created_at,
           pc.status IN ('PAID', 'PENDING_VERIFICATION') AS song,
           pc.status = 'PENDING_VERIFICATION' AS cho_xm,
           coalesce(h.sl, 0) < bl.quantity AS con_phu,
           coalesce(h.hoan, 0) AS hoan, coalesce(h.cho, 0) AS cho,
           coalesce((SELECT sum(t.so_tien) FROM public.tien_hoan_thuoc t
                      WHERE t.clinic_id = bl.clinic_id
                        AND t.payment_bill_line_id = bl.id), 0) AS tra_thuoc
      FROM public.payment_bill_line bl
      LEFT JOIN LATERAL (
           SELECT sum(rl.amount) AS hoan, sum(rl.quantity) AS sl,
                  sum(rl.amount) FILTER (WHERE r.status = 'PENDING') AS cho
             FROM public.payment_refund_line rl
             JOIN public.payment_refund r
               ON r.clinic_id = rl.clinic_id AND r.refund_id = rl.refund_id
            WHERE rl.clinic_id = bl.clinic_id AND rl.payment_bill_line_id = bl.id
              AND r.status IN ('PENDING', 'COMPLETED')) h ON true
      JOIN public.payment_cycle pc
        ON pc.clinic_id = bl.clinic_id AND pc.payment_cycle_id = bl.payment_cycle_id
     WHERE bl.clinic_id = $1::uuid AND bl.billing_owner = 'CLINIC'
       AND ((bl.source_type IN ('exam', 'prescription', 'vat_tu', 'nap_vi')
             AND bl.visit_id::text = ANY($2::text[]))
         OR (bl.source_type IN ('service_order', 'phu_thu')
             AND bl.source_id = ANY($3::text[])))
)
SELECT source_type, source_id, min(visit_id::text) AS visit_id,
       bool_or(song) AS da_thu,
       -- Phí khám hoàn hết thì quầy đòi lại (``bill_service`` nguon_da_phu, E5/E7).
       coalesce(bool_or(song AND con_phu), false) AS con_phu,
       -- greatest, không cộng: quầy hoàn tiền chính là TRẢ khoản khách trả thuốc.
       coalesce(sum(line_total - greatest(hoan, tra_thuoc)) FILTER (WHERE song), 0)
           AS tien_thu,
       coalesce(sum(line_total - hoan) FILTER (WHERE song), 0) AS giu,
       coalesce(sum(cho) FILTER (WHERE song), 0) AS cho,
       coalesce(sum(line_total - hoan) FILTER (WHERE cho_xm), 0) AS cho_ck,
       (array_agg(gia ORDER BY created_at DESC))[1] AS gia_cu,
       min(created_at) FILTER (WHERE song) AS thu_luc
  FROM dong GROUP BY source_type, source_id
"""

_KHAM_SQL = """
SELECT v.visit_id::text AS visit_id,
       EXISTS (SELECT 1 FROM public.consultation c
                WHERE c.clinic_id = v.clinic_id AND c.visit_id = v.visit_id
                  AND c.status = 'completed' AND c.kind <> 'TU_VAN') AS kham_xong,
       coalesce((SELECT array_agg(p.service_price_id::text)
                   FROM public.luot_phi_kham p
                  WHERE p.clinic_id = v.clinic_id AND p.visit_id = v.visit_id
                    AND p.bo_luc IS NULL), '{}') AS kham_song,
       c.chon_tu, c.gia_chon
  FROM public.visit v
  -- Tổng giá dịch vụ khám đang tick; thiếu giá một dịch vụ → NULL (không trần).
  LEFT JOIN LATERAL (
       SELECT min(p.chon_luc) AS chon_tu,
              CASE WHEN bool_and(coalesce(p.don_gia, s.unit_price) IS NOT NULL)
                   THEN sum(coalesce(p.don_gia, s.unit_price)) END AS gia_chon
         FROM public.luot_phi_kham p
         JOIN public.service_price s
           ON s.clinic_id = p.clinic_id AND s.id = p.service_price_id
        WHERE p.clinic_id = v.clinic_id AND p.visit_id = v.visit_id
          AND p.bo_luc IS NULL) c ON true
 WHERE v.clinic_id = $1::uuid AND v.visit_id::text = ANY($2::text[])
"""


def kham_ghi_nhan(nguon_id: str, kham: Mapping[str, Any] | None) -> bool:
    """Phí khám ghi nhận khi lượt khám xong (M1) và dòng còn sống: phí khám mặc
    định (``exam-<lượt>``) luôn sống; dịch vụ khám đã chọn
    (``exam-<lượt>-selected-<giá>``) sống khi dòng chọn chưa bị bỏ."""
    if not kham or not kham.get("kham_xong"):
        return False
    _, sep, gia = nguon_id.partition("-selected-")
    song: Iterable[str] = kham.get("kham_song") or ()
    return not sep or gia in set(song)


def tran_phi_kham(
    nguon_id: str, thu: Mapping[str, Any], kham: Mapping[str, Any] | None
) -> int | None:
    """Trần của phí khám mặc định đã thu: tổng dịch vụ khám tick SAU lúc thu
    ("tick thay", M6). Tick trước lúc thu = dòng khám gộp cũ, không trần."""
    if "-selected-" in nguon_id or not kham or kham.get("gia_chon") is None:
        return None
    luc, chon_tu = thu.get("thu_luc"), kham.get("chon_tu")
    return int(kham["gia_chon"]) if luc and chon_tu and chon_tu > luc else None


def dung_nguon(
    viec: Sequence[Mapping[str, Any]],
    tien: Sequence[Mapping[str, Any]],
    kham: Mapping[str, Mapping[str, Any]],
) -> list[DongNguon]:
    """Ghép việc + tiền + khám thành sự việc từng nguồn. Thuần."""
    t = {(str(r["source_type"]), str(r["source_id"])): r for r in tien}
    out: list[DongNguon] = []
    for r in viec:
        k = (str(r["loai"]), str(r["id"]))
        x = t.pop(k, None) or {}
        lt = None if r["gia_lt"] is None else int(r["gia_lt"])
        cu = x.get("gia_cu")
        out.append(
            DongNguon(
                *k,
                visit_id=str(r["visit_id"]),
                nhom="LIEU_TRINH" if lt is not None else NHOM_THEO_NGUON[k[0]],
                ghi_nhan=bool(r["xong"]),
                da_thu=bool(x.get("da_thu")),
                tien_thu=int(x.get("tien_thu") or 0),
                gia_cu=None if cu is None else int(cu),
                gia_lieu_trinh=lt,
                bo=bool(r["bo"]),
                giu=int(x.get("giu") or 0),
                cho_hoan=int(x.get("cho") or 0),
                cho_ck=int(x.get("cho_ck") or 0),
                goi_tra_truoc=r["goi"],
                giu_trong_goi=bool(r.get("giu_goi")),
            )
        )
    for (st, sid), x in sorted(t.items()):
        if st not in ("exam", "prescription", "vat_tu", NAP_VI):
            continue  # chỉ định / phụ thu đã sang lượt khác: lượt ấy tự tính
        visit = str(x["visit_id"])
        xong = kham_ghi_nhan(sid, kham.get(visit)) if st == "exam" else st != NAP_VI
        _, chon, gia = sid.partition("-selected-")
        song = set((kham.get(visit) or {}).get("kham_song") or ())
        # Phí khám đã hoàn hết = chưa thu, giá theo hoá đơn quầy đang đòi; hoá đơn
        # không còn dòng ấy thì đáng 0 (không lấy giá cũ).
        het_phu = st == "exam" and bool(x["da_thu"]) and not x.get("con_phu", True)
        gia_cu = None if het_phu or x["gia_cu"] is None else int(x["gia_cu"])
        out.append(
            DongNguon(
                st,
                sid,
                visit_id=visit,
                nhom=NHOM_THEO_NGUON[st],
                ghi_nhan=xong and (st == "exam" or bool(x["da_thu"])),
                da_thu=bool(x["da_thu"]) and not het_phu,
                tien_thu=int(x["tien_thu"] or 0),
                gia_cu=gia_cu,
                # dịch vụ khám đã thu rồi bỏ tick (E7) — như tiền thừa; tiền khách
                # gửi vào ví cũng không trả cho việc nào
                bo=st == NAP_VI or (st == "exam" and bool(chon) and gia not in song),
                giu=int(x["giu"] or 0),
                cho_hoan=int(x["cho"] or 0),
                cho_ck=int(x.get("cho_ck") or 0),
                tran=tran_phi_kham(sid, x, kham.get(visit)) if st == "exam" else None,
            )
        )
    return out


def _niem_yet(hd: HoaDon) -> dict[Nguon, int]:
    gia = {
        (d.source_type, d.source_id): int(d.thanh_tien)
        for d in hd.dong
        if d.thanh_tien is not None
    }
    gia.update(hd.truoc_xoa)  # nợ đã xoá không bớt doanh thu đã ghi nhận
    return {k: v for k, v in gia.items() if k[0] in _GIA_NIEM_YET}


async def gia_tri_cac_luot(
    conn: asyncpg.Connection, clinic_id: str, visit_ids: Sequence[str]
) -> dict[Nguon, tuple[DongNguon, int]]:
    """Mọi nguồn đang thuộc các lượt → (sự việc, giá trị ghi nhận bây giờ)."""
    ids = sorted(set(visit_ids))
    if not ids:
        return {}
    viec = await conn.fetch(_VIEC_SQL, clinic_id, ids)
    tien = await conn.fetch(_TIEN_SQL, clinic_id, ids, [str(r["id"]) for r in viec])
    kham = {str(r["visit_id"]): r for r in await conn.fetch(_KHAM_SQL, clinic_id, ids)}
    thieu = await con_thieu_theo_nguon(conn, clinic_id, ids)
    nguon = [
        dataclasses.replace(d, con_thieu=thieu.get((d.nguon_loai, d.nguon_id), 0))
        for d in dung_nguon(viec, tien, kham)
    ]
    co = {(d.nguon_loai, d.nguon_id) for d in nguon}
    gia: dict[Nguon, int] = {}
    # Cả lô một lần: nạp đầu kỳ 17.422 lượt tính từng lượt mất hơn 15 phút.
    hoa_don = await hoa_don_con_no_lo(conn, clinic_id=clinic_id, visit_ids=list(kham))
    for v, k in kham.items():
        g = _niem_yet(hoa_don[v])
        gia.update(g)
        # Phí khám CHƯA thu chỉ có trong hoá đơn tính lại — chưa có dòng nào khác.
        for st, sid in sorted(g.keys() - co):
            if st == "exam":
                nguon.append(DongNguon(st, sid, v, "KHAM", kham_ghi_nhan(sid, k)))
    return {
        (d.nguon_loai, d.nguon_id): (d, gia_tri(d, gia.get((d.nguon_loai, d.nguon_id))))
        for d in nguon
    }


__all__ = [
    "NHOM_THEO_NGUON",
    "DongNguon",
    "Nguon",
    "dung_nguon",
    "gia_tri",
    "gia_tri_cac_luot",
    "kham_ghi_nhan",
]
