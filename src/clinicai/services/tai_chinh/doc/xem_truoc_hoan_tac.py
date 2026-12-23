"""Câu xác nhận của nút "Hoàn tác lần thu": phải trả khách bao nhiêu, còn vướng gì.

Chỉ đọc. Số phải trả = tiền THẬT đang giữ − đã hoàn xong, không phải tổng phiếu:

* trả trộn chờ xác minh: tiền mặt đã ở trong két, chuyển khoản chưa về → trả phần
  tiền mặt (cùng luật với ``dong_tien.tien_mat_truoc``);
* trả bằng Ví: không trả tiền mặt, tiền tự về ví khách (``tra_vi``).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import asyncpg

from clinicai.api.exceptions import NotFoundError

_SQL = """
SELECT c.status, c.kind, c.method = 'VI' AS tra_vi,
       CASE WHEN c.method = 'VI' THEN 0
            WHEN c.status = 'PAID' THEN c.amount
            WHEN c.status = 'PENDING_VERIFICATION' THEN (
                SELECT sum(f.so_tien) FROM payment_cycle_phan f
                 WHERE f.clinic_id = c.clinic_id AND f.cycle_id = c.payment_cycle_id
                   AND f.hinh_thuc = 'CASH')
       END AS da_thu,
       coalesce((SELECT sum(r.amount) FROM payment_refund r
                  WHERE r.clinic_id = c.clinic_id
                    AND r.payment_cycle_id = c.payment_cycle_id
                    AND r.status = 'COMPLETED'), 0) AS da_hoan,
       EXISTS (SELECT 1 FROM payment_refund r
                WHERE r.clinic_id = c.clinic_id
                  AND r.payment_cycle_id = c.payment_cycle_id
                  AND r.status = 'PENDING') AS co_hoan_cho,
       EXISTS (SELECT 1 FROM hoa_don_cong_ty h
                WHERE h.clinic_id = c.clinic_id
                  AND h.payment_cycle_id = c.payment_cycle_id
                  AND h.bo_luc IS NULL) AS co_hoa_don_cong_ty,
       EXISTS (SELECT 1 FROM hoa_don_misa_xuat_dong d
                 JOIN hoa_don_misa_xuat x
                   ON x.id = d.xuat_id AND x.clinic_id = d.clinic_id
                WHERE d.clinic_id = c.clinic_id
                  AND d.payment_cycle_id = c.payment_cycle_id
                  AND x.huy_luc IS NULL) AS da_xuat_misa,
       coalesce((SELECT sum(g.so_luong)
                   FROM thuoc_giao_chua_gan_lo g
                   JOIN prescription p
                     ON p.id = g.prescription_id AND p.clinic_id = g.clinic_id
                   /* rx:gom-ca-lich-su: đơn đã giao, kể cả đã đính chính */
                  WHERE g.clinic_id = c.clinic_id
                    AND p.visit_id = c.visit_id AND c.kind = 'thuoc'
                    AND g.drug_batch_id IS NULL AND g.huy_luc IS NULL), 0)
       + coalesce((SELECT sum(-t.quantity - public.so_da_tra(t.clinic_id, t.id))
                     FROM inventory_txn t
                     JOIN prescription p
                       ON p.id = t.ref_id AND p.clinic_id = t.clinic_id
                     /* rx:gom-ca-lich-su: đã giao, kể cả đã đính chính */
                    WHERE t.clinic_id = c.clinic_id
                      AND p.visit_id = c.visit_id AND c.kind = 'thuoc'
                      AND t.txn_type = 'DISPENSE' AND t.ref_type = 'prescription'
                      AND NOT EXISTS (
                          SELECT 1 FROM inventory_txn r
                           WHERE r.txn_type = 'DISPENSE_REVERSAL'
                             AND r.reverses_txn_id = t.id)), 0) AS thuoc_ve_quay
  FROM payment_cycle c
 WHERE c.clinic_id = $1::uuid AND c.payment_cycle_id = $2::uuid
"""


async def tien_tra_khi_hoan_tac(
    pool: asyncpg.Pool, clinic_id: str, payment_cycle_id: str
) -> dict[str, Any]:
    lan = await pool.fetchrow(_SQL, clinic_id, payment_cycle_id)
    if lan is None:
        raise NotFoundError("Không tìm thấy lần thu này.")
    da_thu, da_hoan = int(lan["da_thu"] or 0), int(lan["da_hoan"])
    return {
        "status": lan["status"],
        "kind": lan["kind"],
        "da_thu": da_thu,
        "da_hoan": da_hoan,
        "phai_tra": max(da_thu - da_hoan, 0),
        "tra_vi": bool(lan["tra_vi"]),
        "co_hoan_cho": bool(lan["co_hoan_cho"]),
        "co_hoa_don_cong_ty": bool(lan["co_hoa_don_cong_ty"]),
        "da_xuat_misa": bool(lan["da_xuat_misa"]),
        "thuoc_ve_quay": Decimal(str(lan["thuoc_ve_quay"])),
    }


__all__ = ["tien_tra_khi_hoan_tac"]
