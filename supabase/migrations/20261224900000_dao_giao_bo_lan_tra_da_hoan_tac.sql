-- Hoàn tác giao / huỷ phiếu thuốc sau khi khách trả NHẦM đã được hoàn tác (24/12/2026).
--
-- `so_da_tra` (03/12) là hàm DUY NHẤT trả lời "đã trả bao nhiêu của lần giao này", bỏ
-- lần trả đã hoàn tác; mã dịch vụ đã dùng nó. Trigger `inventory_txn_ban_hop_le` còn
-- tự cộng `drug_return` (kể cả lần đã hoàn tác) nên hai bên lệch và lệnh huỷ phiếu bị
-- từ chối bằng lỗi máy.
--
-- Chép nguyên định nghĩa ở 20261101100000_kho_quay_that.sql, chỉ đổi hai chỗ tính
-- `da_tra`. Không đổi bảng, không đổi dữ liệu, chạy lại được.
-- Quay lui: chạy lại định nghĩa hàm ở 20261101100000_kho_quay_that.sql.

CREATE OR REPLACE FUNCTION public.inventory_txn_ban_hop_le()
 RETURNS trigger
 LANGUAGE plpgsql
AS $function$
DECLARE
    pl record;
    goc record;
    tra record;
    trang_thai text;
    da_xuat numeric;
    da_hoan numeric;
    da_dao numeric;
    da_go timestamptz;
    da_tra numeric;
BEGIN
    -- Hoàn tác giao (31/10/2026): đảo ĐÚNG một lần giao, phần khách đã trả thì
    -- không đảo (thuốc ấy đã về quầy bằng RETURN_RECEIVED). Khoá dòng giao gốc
    -- để lần trả chạy song song phải xếp hàng (`drug_return_guard` khoá cùng dòng).
    IF NEW.txn_type = 'DISPENSE_REVERSAL' THEN
        SELECT * INTO goc FROM public.inventory_txn
         WHERE id = NEW.reverses_txn_id AND clinic_id = NEW.clinic_id FOR UPDATE;
        da_tra := public.so_da_tra(NEW.clinic_id, NEW.reverses_txn_id);
        IF goc.txn_type IS DISTINCT FROM 'DISPENSE'
           OR goc.drug_batch_id IS DISTINCT FROM NEW.drug_batch_id
           OR goc.ref_id IS DISTINCT FROM NEW.ref_id
           OR goc.allocation_id IS DISTINCT FROM NEW.allocation_id
           OR goc.payment_cycle_id IS DISTINCT FROM NEW.payment_cycle_id
           OR NEW.quantity <> -goc.quantity - da_tra THEN
            RAISE EXCEPTION 'DISPENSE_REVERSAL không khớp lần giao gốc'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.txn_type = 'RETURN_RECEIVED' THEN
        -- Dòng kho của một lần khách trả: đúng lô, đúng số lượng của lần trả.
        SELECT * INTO tra FROM public.drug_return
         WHERE id = NEW.ref_id AND clinic_id = NEW.clinic_id;
        IF tra.drug_batch_id IS DISTINCT FROM NEW.drug_batch_id
           OR tra.returned_qty IS DISTINCT FROM NEW.quantity THEN
            RAISE EXCEPTION 'RETURN_RECEIVED không khớp lần khách trả thuốc'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    -- CP6: DISPENSE luồng cũ (không phân lô) trỏ dòng đơn qua ref_id.
    IF NEW.txn_type = 'DISPENSE' AND NEW.allocation_id IS NULL
       AND NEW.ref_type = 'prescription' THEN
        SELECT removed_at INTO da_go FROM public.prescription
         WHERE id = NEW.ref_id AND clinic_id = NEW.clinic_id FOR SHARE;
        IF da_go IS NOT NULL THEN
            RAISE EXCEPTION 'Dòng đơn đã được bác sĩ đính chính (lịch sử) — không giao'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.txn_type NOT IN ('SALE', 'SALE_REVERSAL')
       AND NOT (NEW.txn_type = 'DISPENSE' AND NEW.allocation_id IS NOT NULL) THEN
        RETURN NEW;
    END IF;
    SELECT * INTO pl FROM public.prescription_allocation
     WHERE id = NEW.allocation_id AND clinic_id = NEW.clinic_id;
    SELECT status INTO trang_thai FROM public.payment_cycle
     WHERE payment_cycle_id = NEW.payment_cycle_id AND clinic_id = NEW.clinic_id;

    IF NEW.txn_type IN ('SALE', 'DISPENSE') THEN
        SELECT removed_at INTO da_go FROM public.prescription
         WHERE id = pl.prescription_id AND clinic_id = NEW.clinic_id FOR SHARE;
    END IF;
    IF NEW.txn_type IN ('SALE', 'DISPENSE') AND da_go IS NOT NULL THEN
        RAISE EXCEPTION 'Dòng đơn đã được bác sĩ đính chính (lịch sử) — không ghi bán / giao mới (đối soát: CP5)'
            USING ERRCODE = 'check_violation';
    END IF;

    IF NEW.txn_type = 'SALE' THEN
        -- Bán TRỌN phân lô, chỉ khi lần thu đã PAID và phân lô còn hiệu lực.
        IF trang_thai IS DISTINCT FROM 'PAID' OR pl.released_at IS NOT NULL
           OR NEW.quantity <> -pl.quantity THEN
            RAISE EXCEPTION 'SALE không khớp phân lô/lần thu đã thu'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSIF NEW.txn_type = 'SALE_REVERSAL' THEN
        -- CP5: đảo ĐÚNG phần chưa giao = bán − đã xuất (tính từ sổ), mỗi SALE
        -- một lần (uq_inventory_txn_dao_mot_lan), và phải có căn cứ tài chính:
        -- lần thu đã huỷ phiếu, HOẶC tổng đã đảo trên dòng đơn ≤ số đã hoàn
        -- xong (COMPLETED) của đúng dòng ảnh chụp hoá đơn ấy.
        PERFORM 1 FROM public.prescription_allocation
          WHERE id = NEW.allocation_id AND clinic_id = NEW.clinic_id FOR UPDATE;
        SELECT * INTO goc FROM public.inventory_txn WHERE id = NEW.reverses_txn_id;
        -- Đã xuất RÒNG: lần giao đã hoàn tác không còn là "đã xuất".
        SELECT coalesce(-sum(d.quantity), 0) INTO da_xuat FROM public.inventory_txn d
         WHERE d.txn_type IN ('DISPENSE', 'DISPENSE_REVERSAL')
           AND d.allocation_id = NEW.allocation_id
           AND d.clinic_id = NEW.clinic_id;
        -- Huỷ phiếu: phần khách đã trả cũng hết nghĩa vụ giao → đảo cả phần ấy.
        -- Lần giao đã đảo thì phần không đảo là phần đã trả lúc ấy, kể cả khi phiếu
        -- trả bị gỡ sau đó (dữ liệu trước 24/12): vẫn phải huỷ được phiếu thu.
        SELECT coalesce(sum(coalesce(-d.quantity - x.quantity,
                                     public.so_da_tra(d.clinic_id, d.id))), 0)
          INTO da_tra
          FROM public.inventory_txn d
          LEFT JOIN public.inventory_txn x
            ON x.reverses_txn_id = d.id AND x.txn_type = 'DISPENSE_REVERSAL'
         WHERE d.txn_type = 'DISPENSE' AND d.allocation_id = NEW.allocation_id
           AND d.clinic_id = NEW.clinic_id;
        IF goc.txn_type IS DISTINCT FROM 'SALE'
           OR goc.allocation_id IS DISTINCT FROM NEW.allocation_id
           OR goc.payment_cycle_id IS DISTINCT FROM NEW.payment_cycle_id
           OR goc.drug_batch_id IS DISTINCT FROM NEW.drug_batch_id
           OR goc.clinic_id IS DISTINCT FROM NEW.clinic_id
           OR NOT (NEW.quantity = -goc.quantity - da_xuat
                   OR (trang_thai = 'VOIDED'
                       AND NEW.quantity = -goc.quantity - da_xuat + da_tra)) THEN
            RAISE EXCEPTION 'SALE_REVERSAL không khớp phần chưa giao của dòng bán gốc'
                USING ERRCODE = 'check_violation';
        END IF;
        IF trang_thai IS DISTINCT FROM 'VOIDED' THEN
            SELECT coalesce(sum(l.quantity), 0) INTO da_hoan
              FROM public.payment_refund_line l
              JOIN public.payment_refund r
                ON r.refund_id = l.refund_id AND r.clinic_id = l.clinic_id
              JOIN public.payment_bill_line b
                ON b.id = l.payment_bill_line_id AND b.clinic_id = l.clinic_id
             WHERE l.clinic_id = NEW.clinic_id
               AND l.payment_cycle_id = NEW.payment_cycle_id
               AND r.status = 'COMPLETED'
               AND b.source_type = 'prescription'
               AND b.source_id = pl.prescription_id::text;
            SELECT coalesce(sum(t.quantity), 0) INTO da_dao
              FROM public.inventory_txn t
              JOIN public.prescription_allocation a
                ON a.id = t.allocation_id AND a.clinic_id = t.clinic_id
             WHERE t.txn_type = 'SALE_REVERSAL' AND t.clinic_id = NEW.clinic_id
               AND t.payment_cycle_id = NEW.payment_cycle_id
               AND a.prescription_id = pl.prescription_id;
            IF da_dao + NEW.quantity > da_hoan THEN
                RAISE EXCEPTION 'Huỷ phần chưa giao cần căn cứ: huỷ phiếu, hoặc đã hoàn tiền đủ (% đã hoàn, cần %)',
                    da_hoan, da_dao + NEW.quantity
                    USING ERRCODE = 'check_violation';
            END IF;
        END IF;
    ELSE
        -- DISPENSE theo phân lô (review CP3 P1-B): lưới cuối ở DB, không chỉ
        -- trong Python — lần thu đang PAID, có SALE chưa đảo, và TỔNG đã xuất
        -- của phân lô (tính từ chính sổ, không từ handed_over_qty) không vượt
        -- số đã phân. Khoá dòng phân lô để hai lệnh ghi thẳng cùng lúc cũng
        -- phải xếp hàng.
        PERFORM 1 FROM public.prescription_allocation
          WHERE id = NEW.allocation_id AND clinic_id = NEW.clinic_id FOR UPDATE;
        IF trang_thai IS DISTINCT FROM 'PAID'
           OR NOT EXISTS (SELECT 1 FROM public.inventory_txn s
                           WHERE s.txn_type = 'SALE'
                             AND s.allocation_id = NEW.allocation_id
                             AND s.payment_cycle_id = NEW.payment_cycle_id
                             AND NOT EXISTS (
                                 SELECT 1 FROM public.inventory_txn r
                                  WHERE r.txn_type = 'SALE_REVERSAL'
                                    AND r.reverses_txn_id = s.id)) THEN
            RAISE EXCEPTION 'DISPENSE theo phân lô: lần thu chưa PAID hoặc chưa bán (đã đảo bán)'
                USING ERRCODE = 'check_violation';
        END IF;
        IF coalesce((SELECT -sum(d.quantity) FROM public.inventory_txn d
                      WHERE d.txn_type IN ('DISPENSE', 'DISPENSE_REVERSAL')
                        AND d.allocation_id = NEW.allocation_id
                        AND d.clinic_id = NEW.clinic_id), 0)
           - NEW.quantity > pl.quantity THEN
            RAISE EXCEPTION 'DISPENSE theo phân lô: vượt số đã phân (%)', pl.quantity
                USING ERRCODE = 'check_violation';
        END IF;
    END IF;
    RETURN NEW;
END $function$;
