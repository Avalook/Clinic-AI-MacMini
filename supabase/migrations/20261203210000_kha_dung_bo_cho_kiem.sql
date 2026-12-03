-- Khả dụng của lô: bỏ phần trừ "thuốc khách trả chờ kiểm" (drug_return.disposition IS NULL).
--
-- Từ 03/12 khách trả thuốc ghi BAN_LAI ngay trong cùng giao dịch
-- (services/khach_tra_thuoc/ghi.py) — không còn bước chờ kiểm, màn chờ kiểm đã xoá.
-- Prod 03/12: bảng drug_return 0 dòng, nên không có lần trả cũ nào đang treo.
-- Hai phần trừ còn lại giữ nguyên y bản 20261101100000_kho_quay_that.sql.
--
-- Gỡ: chạy lại định nghĩa trong 20261101100000_kho_quay_that.sql.

CREATE OR REPLACE FUNCTION public.drug_batch_kha_dung(p_clinic uuid, p_batch uuid)
RETURNS numeric LANGUAGE sql STABLE AS $$
    SELECT b.quantity_on_hand
         - coalesce((
               SELECT sum(a.quantity)
                 FROM public.prescription_allocation a
                 JOIN public.payment_cycle c
                   ON c.payment_cycle_id = a.payment_cycle_id
                  AND c.clinic_id = a.clinic_id
                WHERE a.clinic_id = p_clinic AND a.drug_batch_id = p_batch
                  AND a.released_at IS NULL
                  AND (c.status = 'PENDING_VERIFICATION'
                       OR (c.status = 'PAID' AND NOT EXISTS (
                               SELECT 1 FROM public.inventory_txn s
                                WHERE s.txn_type = 'SALE'
                                  AND s.allocation_id = a.id
                                  AND s.payment_cycle_id = a.payment_cycle_id)))), 0)
         - coalesce((
               SELECT sum(greatest(ban.da_ban - a.handed_over_qty, 0))
                 FROM public.prescription_allocation a
                 CROSS JOIN LATERAL (
                     SELECT coalesce(-sum(t.quantity), 0) AS da_ban
                       FROM public.inventory_txn t
                      WHERE t.allocation_id = a.id AND t.clinic_id = a.clinic_id
                        AND t.txn_type IN ('SALE', 'SALE_REVERSAL')) ban
                WHERE a.clinic_id = p_clinic AND a.drug_batch_id = p_batch
                  AND a.released_at IS NULL), 0)
      FROM public.drug_batch b
     WHERE b.id = p_batch AND b.clinic_id = p_clinic
$$;
