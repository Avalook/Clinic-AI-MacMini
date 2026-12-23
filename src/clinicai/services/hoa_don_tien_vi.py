"""Tiền ví trên tệp hoá đơn: một khoản tiền khách đưa chỉ lên hoá đơn MỘT lần.

Tiền trong ví có hai nguồn:
- tiền của món đã thu rồi bỏ: phiếu gốc còn nguyên trên tệp (chỉ bớt khi trả lại
  khách), nên lần dùng ví sau đó KHÔNG lên tệp nữa;
- tiền khách gửi trước (dòng ``nap_vi``): lúc gửi chưa bán gì nên chưa lên tệp, dùng
  tới đâu thì lên tệp tới đó.

Dùng ví thì trừ tiền gửi trước, hết mới tới tiền của món bỏ — cùng thứ tự với
``tien_thua_service.tru_da_bu``. Lần bù nợ tự động cũng là một lần dùng ví.

Chưa xử lý: món trả bằng tiền của món đã bỏ, rồi chính nó cũng bị bỏ và trả lại tiền
mặt — phiếu gốc vẫn còn trên tệp, kế toán phải tự bớt.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

import asyncpg

#: Mỗi lần gửi ví (+, đã trừ phần trả lại khách) và mỗi lần dùng ví (−) còn hiệu lực
#: của các khách có phiếu trong ``$2``, theo giờ thu.
_VIEC_VI_SQL = """
WITH khach AS (
    SELECT DISTINCT v.clinic_patient_id AS id
      FROM public.payment_cycle pc
      JOIN public.visit v ON v.clinic_id = pc.clinic_id AND v.visit_id = pc.visit_id
     WHERE pc.clinic_id = $1::uuid AND pc.payment_cycle_id = ANY($2::uuid[])
       AND pc.method = 'VI' AND pc.status = 'PAID'
)
SELECT v.clinic_patient_id::text AS khach, pc.payment_cycle_id::text AS id,
       pc.method = 'VI' AS dung, pc.paid_at,
       CASE WHEN pc.method = 'VI' THEN pc.amount ELSE coalesce((
           SELECT sum(bl.line_total - coalesce((
                      SELECT sum(rl.amount)
                        FROM public.payment_refund_line rl
                        JOIN public.payment_refund r
                          ON r.clinic_id = rl.clinic_id AND r.refund_id = rl.refund_id
                       WHERE rl.clinic_id = bl.clinic_id
                         AND rl.payment_bill_line_id = bl.id
                         AND r.status = 'COMPLETED'), 0))
             FROM public.payment_bill_line bl
            WHERE bl.clinic_id = pc.clinic_id
              AND bl.payment_cycle_id = pc.payment_cycle_id
              AND bl.source_type = 'nap_vi'), 0) END AS so_tien
  FROM khach k
  JOIN public.visit v ON v.clinic_id = $1::uuid AND v.clinic_patient_id = k.id
  JOIN public.payment_cycle pc
    ON pc.clinic_id = v.clinic_id AND pc.visit_id = v.visit_id
 WHERE pc.status = 'PAID'
 ORDER BY pc.paid_at, pc.method = 'VI', pc.payment_cycle_id
"""


def tien_len_hoa_don(viec: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """Phiếu trả bằng ví → số tiền của nó chưa từng lên hoá đơn. Thuần; ``viec`` xếp
    theo giờ."""
    gui: dict[str, int] = {}
    out: dict[str, int] = {}
    for v in viec:
        khach, so = str(v["khach"]), int(v["so_tien"])
        if not v["dung"]:
            gui[khach] = gui.get(khach, 0) + so
            continue
        lay = min(max(gui.get(khach, 0), 0), so)
        gui[khach] = gui.get(khach, 0) - lay
        out[str(v["id"])] = lay
    return out


def _cat_dong(dong: Sequence[Mapping[str, Any]], con: int) -> list[dict[str, Any]]:
    """Giữ các dòng đầu tới đúng ``con`` đồng; dòng cuối có thể chỉ còn một phần."""
    out: list[dict[str, Any]] = []
    for d in dong:
        tien = min(int(d["thanh_tien"]), con)
        if tien <= 0:
            break
        con -= tien
        x = dict(d)
        if tien < int(d["thanh_tien"]):
            sl = float(d["so_luong"])
            gia = tien / sl if sl > 0 else float(tien)
            x |= {
                "thanh_tien": tien,
                "don_gia": int(gia) if gia.is_integer() else round(gia, 4),
                "giam_gia": 0,
                "truoc_giam": tien,
            }
        out.append(x)
    return out


def bo_tien_da_xuat(
    hoa_don: Sequence[dict[str, Any]], duoc: Mapping[str, int]
) -> list[dict[str, Any]]:
    """Phiếu trả bằng ví chỉ giữ phần tiền chưa lên hoá đơn, hết thì bỏ phiếu; đánh lại
    số thứ tự. Thuần. ``duoc``: xem ``tien_len_hoa_don``."""
    out: list[dict[str, Any]] = []
    for h in hoa_don:
        if h["payment_cycle_id"] in duoc:
            dong = _cat_dong(h["dong"], duoc[h["payment_cycle_id"]])
            if not dong:
                continue
            h = {**h, "dong": dong, "tong": sum(d["thanh_tien"] for d in dong)}
        out.append({**h, "stt": len(out) + 1})
    return out


async def loc_tien_vi(
    conn: asyncpg.Connection,
    clinic_id: str,
    ids: Sequence[str],
    hoa_don: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Hoá đơn của các phiếu ``ids``, sau khi bỏ tiền ví đã lên hoá đơn trước đó."""
    viec = await conn.fetch(_VIEC_VI_SQL, clinic_id, ids)
    return bo_tien_da_xuat(hoa_don, tien_len_hoa_don(viec))


__all__ = ["bo_tien_da_xuat", "loc_tien_vi", "tien_len_hoa_don"]
