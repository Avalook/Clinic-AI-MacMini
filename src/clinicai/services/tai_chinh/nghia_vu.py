"""Bốn số dư HIỆN TẠI của khách — một luật (kế hoạch tài chính mục 4.5).

Số dư của khách = cộng số dư từng PHẦN:

- ``luot:<id>``  mọi nguồn tiền đang thuộc một lượt (chỉ định, phụ thu, phí khám,
  thuốc, vật tư). Mỗi nguồn: tiền phòng khám đang giữ (``giu`` = đã thu − đã hoàn)
  so với giá trị ghi nhận của nó (``gia_tri.py``, cùng luật sổ doanh thu):
    * đã ghi nhận: giữ thừa → ví (khách trả thuốc), giữ thiếu → khách nợ;
    * chưa ghi nhận, việc bị bỏ / không làm → ví;
    * chưa ghi nhận, việc còn làm được → nhận trước.
  Buổi liệu trình trả bằng tiền trả trước không tính ở đây mà ở phần gói.
- ``lieu_trinh:<id>``  tiền trả trước của gói − giá trị các buổi đã làm bằng tiền ấy:
  còn dư → nhận trước (gói đang làm) hoặc ví (gói đã dừng / xong); thiếu → khách nợ.

Chờ hoàn = phiếu hoàn đang chờ chi của phần đó. Chia theo phần để mỗi sự kiện chỉ
tính lại phần nó chạm (mỗi lượt cần tính lại hoá đơn — tính cả trăm lượt của một
khách mỗi lần là quá nặng); đọc số dư của khách thì cộng dòng cuối từng phần.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import astuple

import asyncpg

from clinicai.services.tai_chinh.doc.nghia_vu import SoDu
from clinicai.services.tai_chinh.gia_tri import DongNguon, Nguon, gia_tri_cac_luot

KHONG = SoDu(0, 0, 0, 0)


def cong(a: SoDu, b: SoDu) -> SoDu:
    return SoDu(*(x + y for x, y in zip(astuple(a), astuple(b), strict=True)))


def ap_xoa_no(sd: SoDu, xoa: int) -> SoDu:
    """Phần lượt sau khi trừ nợ quản lý đã xoá (còn hiệu lực). Xoá chỉ có hiệu lực
    tới số nợ đang có: nợ nhỏ đi sau đó (hoàn tác làm xong, khách trả) thì phần
    xoá thừa tự về 0 — không biến thành ví, phương trình cân vẫn đúng nhờ
    ``no_da_xoa`` giảm theo."""
    hieu_luc = min(max(xoa, 0), sd.khach_no)
    return dataclasses.replace(
        sd, khach_no=sd.khach_no - hieu_luc, no_da_xoa=sd.no_da_xoa + hieu_luc
    )


def so_du_nguon(d: DongNguon, gia: int) -> SoDu:
    """Phần một nguồn góp vào số dư. Thuần. ``gia``: giá trị ghi nhận hiện tại."""
    if d.goi_tra_truoc is not None and not d.da_thu:
        return KHONG  # buổi trả bằng tiền trả trước — tính ở phần gói
    ch = d.cho_hoan
    if d.giu_trong_goi:
        # Tiền ĐÃ VỀ nằm ở phần gói (``_GOI_SQL``); chuyển khoản còn chờ thì gói chưa
        # nhận, giữ ở đây tới khi xác minh — không thì biến mất giữa chừng.
        return SoDu(0, max(d.cho_ck, 0), ch, 0)
    # Ví chỉ từ tiền ĐÃ VỀ: CK chờ xác minh coi là đã trả (không phải khách nợ)
    # nhưng chưa thành ví — phần thừa chưa về nằm ở nhận trước tới khi xác minh.
    da_ve = d.giu - d.cho_ck
    if d.ghi_nhan:
        vi = max(da_ve - gia, 0)
        return SoDu(vi, max(d.giu - gia, 0) - vi, ch, max(gia - d.giu, 0))
    if d.bo:
        vi = max(da_ve, 0)
        return SoDu(vi, max(d.giu, 0) - vi, ch, 0)
    return SoDu(0, d.giu, ch, 0)


def so_du_luot(nguon: Iterable[tuple[DongNguon, int]]) -> SoDu:
    tong = KHONG
    for d, gia in nguon:
        tong = cong(tong, so_du_nguon(d, gia))
    return tong


@dataclasses.dataclass(frozen=True)
class Goi:
    """Sự việc của một liệu trình: tiền trả trước đang giữ, chờ hoàn, giá trị buổi
    đã làm bằng tiền ấy, gói đã hết (dừng / xong) chưa."""

    lieu_trinh_id: str
    giu: int
    cho_hoan: int
    da_dung: int
    het: bool
    #: phần ``giu`` ở lần thu CK chờ xác minh — chưa về, không thành ví
    cho_ck: int = 0


def so_du_goi(g: Goi) -> SoDu:
    con = g.giu - g.da_dung
    du, no = max(con, 0), max(-con, 0)
    if g.het:
        vi = max(con - g.cho_ck, 0)
        return SoDu(vi, du - vi, g.cho_hoan, no)
    return SoDu(0, du, g.cho_hoan, no)


#: Liệu trình của các khách: tiền trả trước (dòng ``lieu_trinh`` của lần thu còn
#: hiệu lực − đã hoàn) + buổi lẻ đã huỷ gói đang giữ, đều theo số tiền THẬT đã trả;
#: chờ hoàn; giá trị các buổi trả trước đã làm (chưa thu lẻ).
_GOI_SQL = """
SELECT lt.id::text AS lieu_trinh_id, lt.clinic_patient_id::text AS khach,
       lt.trang_thai IN ('DUNG', 'XONG') AS het,
       coalesce(t.giu, 0) + coalesce((
           SELECT sum(bl.line_total - coalesce((
                      SELECT sum(rl.amount)
                        FROM public.payment_refund_line rl
                        JOIN public.payment_refund r
                          ON r.clinic_id = rl.clinic_id AND r.refund_id = rl.refund_id
                       WHERE rl.clinic_id = bl.clinic_id
                         AND rl.payment_bill_line_id = bl.id
                         AND r.status IN ('PENDING', 'COMPLETED')), 0))
             FROM public.lieu_trinh_dong_giu(lt.clinic_id, lt.id) g
             JOIN public.payment_bill_line bl
               ON bl.clinic_id = lt.clinic_id AND bl.id = g.giu_line_id), 0) AS giu,
       coalesce(t.cho, 0) AS cho, coalesce(t.cho_ck, 0) AS cho_ck,
       (SELECT sum(gb.gia)
          FROM public.lieu_trinh_gia_buoi(lt.clinic_id, lt.id) gb
          JOIN public.service_order o
            ON o.clinic_id = lt.clinic_id AND o.id = gb.order_id
         WHERE o.execution_status = 'COMPLETED'
              AND NOT EXISTS (
                  SELECT 1 FROM public.payment_bill_line bl
                    JOIN public.payment_cycle c
                      ON c.clinic_id = bl.clinic_id
                     AND c.payment_cycle_id = bl.payment_cycle_id
                   WHERE bl.clinic_id = o.clinic_id
                     AND bl.source_type = 'service_order'
                     AND bl.source_id = o.id::text
                     AND c.status IN ('PAID', 'PENDING_VERIFICATION'))
       ) AS da_dung
  FROM public.lieu_trinh lt
  LEFT JOIN LATERAL (
       SELECT sum(bl.line_total - coalesce(h.hoan, 0)) AS giu, sum(h.cho) AS cho,
              sum(bl.line_total - coalesce(h.hoan, 0))
                  FILTER (WHERE c.status = 'PENDING_VERIFICATION') AS cho_ck
         FROM public.payment_bill_line bl
         JOIN public.payment_cycle c
           ON c.clinic_id = bl.clinic_id AND c.payment_cycle_id = bl.payment_cycle_id
         LEFT JOIN LATERAL (
              SELECT sum(rl.amount) AS hoan,
                     sum(rl.amount) FILTER (WHERE r.status = 'PENDING') AS cho
                FROM public.payment_refund_line rl
                JOIN public.payment_refund r
                  ON r.clinic_id = rl.clinic_id AND r.refund_id = rl.refund_id
               WHERE rl.clinic_id = bl.clinic_id AND rl.payment_bill_line_id = bl.id
                 AND r.status IN ('PENDING', 'COMPLETED')) h ON true
         -- dòng trả trước trỏ tới lần đăng ký trả trước, không tới liệu trình
         JOIN public.lieu_trinh_tra_truoc tt
           ON tt.clinic_id = bl.clinic_id AND tt.id::text = bl.source_id
        WHERE bl.clinic_id = lt.clinic_id AND bl.source_type = 'lieu_trinh'
          AND tt.lieu_trinh_id = lt.id AND bl.billing_owner = 'CLINIC'
          AND c.status IN ('PAID', 'PENDING_VERIFICATION')) t ON true
 WHERE lt.clinic_id = $1::uuid AND lt.clinic_patient_id::text = ANY($2::text[])
"""


async def so_du_cac_goi(
    conn: asyncpg.Connection, clinic_id: str, khach_ids: Sequence[str]
) -> dict[str, tuple[str, SoDu]]:
    """``lieu_trinh:<id>`` → (khách, số dư) cho mọi liệu trình của các khách."""
    if not khach_ids:
        return {}
    out: dict[str, tuple[str, SoDu]] = {}
    for r in await conn.fetch(_GOI_SQL, clinic_id, sorted(set(khach_ids))):
        g = Goi(
            str(r["lieu_trinh_id"]),
            int(r["giu"]),
            int(r["cho"]),
            int(r["da_dung"] or 0),
            bool(r["het"]),
            int(r["cho_ck"] or 0),
        )
        out[f"lieu_trinh:{g.lieu_trinh_id}"] = (str(r["khach"]), so_du_goi(g))
    return out


#: Nợ đã xoá còn hiệu lực (chưa khôi phục) — bảng ``xoa_no`` (3b), từng dòng nguồn.
#: Lần xoá cũ không ghi chi tiết dòng → nguồn trống, trừ vào tổng của lượt.
_XOA_SQL = """
SELECT x.visit_id::text AS visit_id, coalesce(d.nguon_loai, '') AS nguon_loai,
       coalesce(d.nguon_id, '') AS nguon_id, sum(coalesce(d.so_tien, x.so_tien)) AS xoa
  FROM public.xoa_no x
  LEFT JOIN LATERAL jsonb_to_recordset(x.dong)
       AS d(nguon_loai text, nguon_id text, so_tien numeric) ON true
 WHERE x.clinic_id = $1::uuid AND x.visit_id::text = ANY($2::text[])
   AND x.khoi_phuc_luc IS NULL
 GROUP BY 1, 2, 3
"""


async def so_du_cac_luot(
    conn: asyncpg.Connection,
    clinic_id: str,
    visit_ids: Sequence[str],
    nguon: Mapping[Nguon, tuple[DongNguon, int]] | None = None,
) -> dict[str, SoDu]:
    """``luot:<id>`` → số dư phần lượt, cho từng lượt hỏi (lượt không còn nguồn
    nào vẫn có mặt với số 0 — để sổ ghi được dòng về 0). ``nguon``: đã đọc sẵn."""
    if nguon is None:
        nguon = await gia_tri_cac_luot(conn, clinic_id, visit_ids)
    luot = list(dict.fromkeys(visit_ids))
    xoa = {
        (str(r["visit_id"]), str(r["nguon_loai"]), str(r["nguon_id"])): int(r["xoa"])
        for r in await conn.fetch(_XOA_SQL, clinic_id, luot)
    }
    # Trừ đúng dòng đã xoá, như quầy (``chinh_hoa_don.tru_xoa_no``): món làm thêm sau
    # đó vẫn là nợ, không bị phần xoá của món khác che.
    out = dict.fromkeys(luot, KHONG)
    for d, gia in nguon.values():
        if d.visit_id in out:
            k = (d.visit_id, d.nguon_loai, d.nguon_id)
            sd = ap_xoa_no(so_du_nguon(d, gia), xoa.get(k, 0))
            out[d.visit_id] = cong(out[d.visit_id], sd)
    return {
        f"luot:{v}": ap_xoa_no(sd, xoa.get((v, "", ""), 0)) for v, sd in out.items()
    }


async def khoa_khach(conn: asyncpg.Connection, clinic_id: str, khach: str) -> None:
    """Khoá giao dịch theo khách: mọi lệnh tiêu ví (trả bằng ví, hoàn) kiểm ví không
    âm lần lượt (``vi.chan_vi_am``). Lấy SAU khi đã khoá lượt. Bên ghi sổ có khoá
    riêng (``so_nghia_vu.khoa_so_nghia_vu``)."""
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtext($1))",
        f"tieu_vi_khach:{clinic_id}:{khach}",
    )


#: Đã trả bằng ví (hình thức ``VI``, lần thu còn hiệu lực) theo khách — 3c.
_DA_DUNG_VI_SQL = """
SELECT v.clinic_patient_id::text AS khach, sum(pc.amount) AS so_tien
  FROM public.payment_cycle pc
  JOIN public.visit v ON v.visit_id = pc.visit_id AND v.clinic_id = pc.clinic_id
 WHERE pc.clinic_id = $1::uuid AND pc.method = 'VI' AND pc.status = 'PAID'
   AND v.clinic_patient_id::text = ANY($2::text[])
 GROUP BY v.clinic_patient_id
"""


async def so_du_cac_vi(
    conn: asyncpg.Connection, clinic_id: str, khach_ids: Sequence[str]
) -> dict[str, SoDu]:
    """Phần ``vi`` của từng khách: ví âm đúng số đã trả bằng ví. Tiền dư nằm ở
    phần lượt / gói nơi nó sinh ra; ví khả dụng = cộng ví mọi phần."""
    da_dung = {
        str(r["khach"]): int(r["so_tien"])
        for r in await conn.fetch(_DA_DUNG_VI_SQL, clinic_id, list(khach_ids))
    }
    return {kh: SoDu(-da_dung.get(kh, 0), 0, 0, 0) for kh in khach_ids}


__all__ = [
    "KHONG",
    "Goi",
    "cong",
    "khoa_khach",
    "so_du_cac_goi",
    "so_du_cac_luot",
    "so_du_cac_vi",
    "so_du_goi",
    "so_du_luot",
    "so_du_nguon",
]
