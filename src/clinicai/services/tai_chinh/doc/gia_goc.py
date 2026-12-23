"""Doanh thu nhìn theo cách phòng khám đọc: Giá gốc − Giảm giá − Trả lại = Thuần.

Sổ ``so_doanh_thu`` ghi giá trị SAU giảm khi khách trả tiền trước rồi mới làm, nên
"gộp" của sổ không phải giá niêm yết và phần giảm giá không hiện ở đâu. Module này
không đổi sổ; nó tách từng dòng sổ thành ba phần, luôn cộng lại đúng số của dòng:

- dòng tăng: giá gốc = số ghi + phần giảm đã nằm sẵn trong hoá đơn lúc ấy
  (``payment_bill_line.discount_allocated`` của lần thu còn hiệu lực);
- dòng giảm do THU TIỀN (làm trước, lúc thu mới giảm giá): là giảm giá;
- dòng giảm khác (hoàn tác làm xong, khách trả lại, huỷ phiếu thuốc): là trả lại.

Bấm nhầm rồi làm lại không phải bán hai lần. Hai loại dòng là dòng ĐẢO, trừ lại đúng ô
đã cộng: tăng do HOÀN TÁC LẦN THU (giá về như trước giảm) trừ ô giảm giá; hoàn tác làm
xong mà trong kỳ lại ghi nhận tiếp thì trừ ô giá gốc và giảm giá, không là trả lại.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

import asyncpg

from clinicai.services.tai_chinh.doc.bao_cao_dich_vu import DONG_SO_SQL
from clinicai.services.tai_chinh.doc.doanh_thu import NHOM

#: Sự kiện "khách trả tiền": giá trị giảm đúng lúc ấy chỉ có thể vì giảm giá.
SU_KIEN_THU = (
    "payment.service_collected",
    "payment.medicine_collected",
    "payment.transfer_pending",
)
#: Ô bấm được của khối doanh thu. Khoá lạ → 422, không ghép vào SQL.
O_DOANH_THU = {
    "gia_goc": "gia_goc",
    "giam_gia": "giam_gia",
    "tra_lai": "tra_lai",
    "thuan": "so_tien",
}

#: Dòng chỉ đổi phần giảm giá: giảm lúc khách trả, hoặc tăng lại lúc hoàn tác lần thu.
_LA_GIAM_GIA = (
    f"(CASE WHEN x.so_tien < 0"
    f" THEN x.su_kien_ten IN ({', '.join(repr(s) for s in SU_KIEN_THU)})"
    " ELSE x.su_kien_ten = 'payment.collection_undone' END)"
)
#: Dòng cộng (hoặc trừ lại) cả giá gốc lẫn giảm giá.
_LA_GIA_GOC = "(x.so_tien > 0 OR d.lam_lai)"

#: Dòng sổ của kỳ kèm ba phần. $1 phòng khám · $2, $3 kỳ.
DONG_GIA_GOC_SQL = f"""
SELECT x.*,
       CASE WHEN {_LA_GIAM_GIA} THEN 0
            WHEN {_LA_GIA_GOC} THEN x.so_tien + g.giam * sign(x.so_tien)
            ELSE 0 END AS gia_goc,
       CASE WHEN {_LA_GIAM_GIA} THEN -x.so_tien
            WHEN {_LA_GIA_GOC} THEN g.giam * sign(x.so_tien) ELSE 0 END AS giam_gia,
       CASE WHEN {_LA_GIAM_GIA} OR {_LA_GIA_GOC} THEN 0
            ELSE -x.so_tien END AS tra_lai
  FROM ({DONG_SO_SQL}) x
 CROSS JOIN LATERAL (
       SELECT x.loai = 'DAO' AND EXISTS (
              SELECT 1 FROM public.so_doanh_thu s
               WHERE s.clinic_id = $1::uuid AND s.nguon_loai = x.nguon_loai
                 AND s.nguon_id = x.nguon_id AND s.seq > x.seq AND s.luc < $3
                 AND s.loai = 'GHI_NHAN') AS lam_lai) d
 CROSS JOIN LATERAL (
       SELECT coalesce(sum(bl.discount_allocated), 0) AS giam
         FROM public.payment_bill_line bl
         JOIN public.payment_cycle pc
           ON pc.clinic_id = bl.clinic_id AND pc.payment_cycle_id = bl.payment_cycle_id
        WHERE x.loai IN ('GHI_NHAN', 'DAO') AND bl.clinic_id = $1::uuid
          AND bl.source_type = x.nguon_loai AND bl.source_id = x.nguon_id
          AND bl.billing_owner = 'CLINIC' AND pc.created_at <= x.luc
          -- lần thu đã huỷ / CK chờ đã bỏ TRƯỚC lúc ghi nhận: phần giảm ấy không còn
          AND (pc.status IN ('PAID', 'PENDING_VERIFICATION') OR pc.closed_at > x.luc)
     ) g
"""

_THEO_NHOM_SQL = f"""
SELECT y.nhom, sum(y.gia_goc) AS gia_goc, sum(y.giam_gia) AS giam_gia,
       sum(y.tra_lai) AS tra_lai, sum(y.so_tien) AS thuan
  FROM ({DONG_GIA_GOC_SQL}) y
 GROUP BY y.nhom
"""

_O = tuple(O_DOANH_THU)


def gom_gia_goc(dong: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Dòng theo nhóm → đủ năm nhóm + tổng. Thuần."""
    theo = {n: dict.fromkeys(_O, 0) for n in NHOM}
    for r in dong:
        for o in _O:
            theo[str(r["nhom"])][o] += int(r[o])
    return {
        "theo_nhom": theo,
        "tong": {o: sum(n[o] for n in theo.values()) for o in _O},
    }


async def gia_goc_ky(
    conn: asyncpg.Connection, *, clinic_id: str, tu: datetime, den: datetime
) -> dict[str, Any]:
    """Giá gốc, giảm giá, trả lại, thuần của phòng khám trong ``[tu, den)``."""
    return gom_gia_goc(await conn.fetch(_THEO_NHOM_SQL, clinic_id, tu, den))


__all__ = [
    "DONG_GIA_GOC_SQL",
    "O_DOANH_THU",
    "SU_KIEN_THU",
    "gia_goc_ky",
    "gom_gia_goc",
]
