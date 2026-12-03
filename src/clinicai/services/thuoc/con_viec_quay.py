"""DÒNG ĐƠN CÒN VIỆC ở màn Cấp thuốc ($2 = đầu ngày VN).

Một điều kiện, dùng cho cả câu chọn lượt lẫn câu đọc dòng của
`ban_thuoc_service` — hai câu không được lệch nhau.

Hết việc (chỉ còn hiện trong NGÀY xảy ra, ở tab "Xong hôm nay"):
  · đã chốt — ngày chốt;
  · đã giao đủ (`dispense_status` 'CAP_DU') — ngày giao;
  · khách KHÔNG mua (`purchased_qty` = 0, thu ngân bỏ tick) mà lượt đã thu tiền
    thuốc — ngày thu. Tuyền 03/12: "tạo bill thu tiền là giao thuốc rồi còn ấn
    giao cái gì" — thu xong máy tự giao phần khách mua; phần không mua không còn
    gì để giao. Chưa thu thì dòng bỏ tick vẫn còn việc (thu ngân tick lại được).
Cùng luật với cờ `xong` của từng dòng (`ban_thuoc_service._dong`).
"""

CON_VIEC = """
    ((r.removed_at IS NULL AND coalesce(r.closed_at,
        CASE WHEN r.dispense_status = 'CAP_DU' THEN r.dispensed_at
             WHEN r.purchased_qty = 0 AND r.dispensed_qty = 0 THEN (
                 SELECT max(coalesce(c.paid_at, c.created_at))
                   FROM public.payment_cycle c
                  WHERE c.clinic_id = r.clinic_id AND c.visit_id = r.visit_id
                    AND c.kind = 'thuoc' AND c.status = 'PAID')
        END, $2) >= $2)
     -- CP6: dòng bác sĩ đã đính chính (lịch sử) chỉ hiện khi còn việc đối
     -- soát ở quầy: đính chính hôm nay, còn phần đã bán chưa giao, hoặc lô
     -- còn gắn lần thu đang chờ.
     OR (r.removed_at IS NOT NULL
         AND (r.removed_at >= $2
              OR EXISTS (
                  SELECT 1 FROM public.prescription_allocation a
                    JOIN public.inventory_txn s
                      ON s.allocation_id = a.id
                     AND s.clinic_id = a.clinic_id
                     AND s.txn_type = 'SALE'
                   WHERE a.clinic_id = r.clinic_id
                     AND a.prescription_id = r.id
                     AND NOT EXISTS (
                         SELECT 1 FROM public.inventory_txn x
                          WHERE x.txn_type = 'SALE_REVERSAL'
                            AND x.reverses_txn_id = s.id)
                     AND -s.quantity > coalesce((
                         SELECT -sum(d.quantity)
                           FROM public.inventory_txn d
                          WHERE d.txn_type IN ('DISPENSE', 'DISPENSE_REVERSAL')
                            AND d.allocation_id = a.id), 0))
              OR EXISTS (
                  SELECT 1 FROM public.prescription_allocation a
                    JOIN public.payment_cycle c
                      ON c.payment_cycle_id = a.payment_cycle_id
                     AND c.clinic_id = a.clinic_id
                   WHERE a.clinic_id = r.clinic_id
                     AND a.prescription_id = r.id
                     AND a.released_at IS NULL
                     AND c.status = 'PENDING_VERIFICATION'))))
"""
