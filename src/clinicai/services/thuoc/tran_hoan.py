"""Trần hoàn tiền thuốc khi khách ĐÃ có phiếu trả ở kho (lỗi F01, 22/12/2026).

Kho nhận thuốc trả chỉ ghi `tien_hoan_thuoc`; tiền ra ở quầy. Trần cũ chỉ nhìn "đã
thu − đã hoàn" nên khách trả 2 viên, quầy hoàn 2 viên được hai lần. Dòng đã có phiếu
trả VÀ đã hoàn rồi thì lần hoàn nữa chỉ được tới: phần chưa giao + phần khách đã trả ở
kho − phần đã hoàn.

Giữ như cũ, vì là luật đang chạy (KB8): dòng chưa có phiếu trả (quầy hoàn trước, kho
nhận sau), và lần hoàn ĐẦU TIÊN — quầy được hoàn cả phiếu dù khách chỉ trả một phần.
Người gọi đang khoá lượt (`_khoa_luot`), phiếu trả và phiếu hoàn của cùng lượt cũng
khoá lượt ấy, nên hai quầy bấm cùng lúc tính lần lượt.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

import asyncpg

from clinicai.api.exceptions import ConflictError
from clinicai.services.phan_lo_service import so


@dataclass(frozen=True)
class TranTra:
    """Một dòng thuốc đã có phiếu trả và đã hoàn. Số theo đơn vị ĐÃ BÁN."""

    ten: str
    da_tra: Decimal
    da_hoan: Decimal
    chua_giao: Decimal

    @property
    def con(self) -> Decimal:
        return max(self.chua_giao + self.da_tra - self.da_hoan, Decimal(0))


_SQL = """
SELECT b.id::text AS id, b.name_snapshot AS ten, t.da_tra,
       greatest(b.quantity - coalesce(p.dispensed_qty, 0), 0) AS chua_giao,
       coalesce((SELECT sum(l.quantity) FROM public.payment_refund_line l
                   JOIN public.payment_refund r
                     ON r.refund_id = l.refund_id AND r.clinic_id = l.clinic_id
                  WHERE l.clinic_id = b.clinic_id AND l.payment_bill_line_id = b.id
                    AND r.status IN ('PENDING', 'COMPLETED')), 0) AS da_hoan
  FROM public.payment_bill_line b
  JOIN LATERAL (
       SELECT sum(x.so_luong_ban) AS da_tra FROM public.tien_hoan_thuoc x
        WHERE x.clinic_id = b.clinic_id AND x.payment_bill_line_id = b.id) t
    ON t.da_tra > 0
  -- rx:gom-ca-lich-su: hoàn tiền theo dòng ĐÃ THU, kể cả dòng bác sĩ đã đính chính
  LEFT JOIN public.prescription p
    ON p.clinic_id = b.clinic_id AND p.id::text = b.source_id
 WHERE b.clinic_id = $1::uuid AND b.payment_cycle_id = $2::uuid
   AND b.source_type = 'prescription'
"""


async def doc_tran(
    conn: asyncpg.Connection, clinic_id: str, payment_cycle_id: str
) -> dict[str, TranTra]:
    """{dòng hoá đơn: trần}. Chỉ có dòng thuốc đã có phiếu khách trả và đã hoàn."""
    return {
        str(r["id"]): TranTra(
            str(r["ten"]),
            Decimal(str(r["da_tra"])),
            Decimal(str(r["da_hoan"])),
            Decimal(str(r["chua_giao"])),
        )
        for r in await conn.fetch(_SQL, clinic_id, payment_cycle_id)
        if r["da_hoan"] > 0
    }


def con_sau_tran(tran: Mapping[str, TranTra], ma: str, con: Decimal) -> Decimal:
    """Số còn hoàn được để hiện ở màn: trần thu, siết thêm theo phiếu trả. Thuần."""
    return min(con, tran[ma].con) if ma in tran else con


async def chan_qua_so_tra(
    conn: asyncpg.Connection,
    clinic_id: str,
    payment_cycle_id: str,
    yeu_cau: Mapping[str, Decimal],
) -> None:
    """Hoàn quá số khách đã trả ở kho → 409, nói rõ đã trả và đã hoàn bao nhiêu."""
    for ma, t in (await doc_tran(conn, clinic_id, payment_cycle_id)).items():
        if yeu_cau.get(ma, Decimal(0)) > t.con:
            raise ConflictError(
                f"“{t.ten}”: khách mới trả {so(t.da_tra)} ở kho, đã hoàn tiền "
                f"{so(t.da_hoan)} — còn hoàn được {so(t.con)}. Khách trả thêm thuốc "
                "thì kho ghi phiếu nhận trước."
            )


__all__ = ["TranTra", "chan_qua_so_tra", "con_sau_tran", "doc_tran"]
