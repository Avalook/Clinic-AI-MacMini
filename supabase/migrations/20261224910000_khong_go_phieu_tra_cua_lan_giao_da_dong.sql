-- Không gỡ phiếu khách trả khi lần giao đã hoàn tác / lần thu đã huỷ (24/12/2026).
--
-- Giao 5, khách trả 2, huỷ phiếu thu: cả 5 viên đã về lô (2 bằng phiếu trả, 3 bằng dòng
-- đảo). Gỡ phiếu trả sau đó rút thêm 2 viên khỏi lô mà không lần giao nào nhận lại, tồn
-- hụt đúng 2. Bấm gần như cùng lúc cũng hụt.
--
-- 1. "Lần giao này đã đóng chưa, vì sao" = MỘT hàm `lan_giao_da_dong`: dịch vụ gọi để nói
--    câu dễ hiểu, trigger gọi để chốt.
-- 2. Trigger trên phiếu gỡ khoá dòng giao gốc rồi mới hỏi: xếp hàng với dòng đảo
--    (`inventory_txn_ban_hop_le` khoá cùng dòng). SO-LUAT luật 6.2.
--
-- Không đổi bảng, không sửa dữ liệu cũ, chạy lại được. Quay lui:
--   DROP TRIGGER trg_phieu_kho_go_tra_hop_le ON public.phieu_kho;
--   DROP FUNCTION public.phieu_kho_go_tra_hop_le();
--   DROP FUNCTION public.lan_giao_da_dong(uuid, uuid);  -- sau khi lùi mã dịch vụ

CREATE OR REPLACE FUNCTION public.lan_giao_da_dong(p_clinic uuid, p_dispense uuid)
RETURNS text LANGUAGE sql STABLE AS $$
    SELECT CASE
        -- Huỷ lần thu đưa mọi lần giao của lượt về lô. Khách đã trả hết thì không có
        -- dòng đảo nào để nhìn, nên phải hỏi thẳng lần thu.
        WHEN EXISTS (SELECT 1 FROM public.prescription p
                       JOIN public.payment_cycle c
                         ON c.clinic_id = p.clinic_id AND c.visit_id = p.visit_id
                        AND c.kind = 'thuoc' AND c.status = 'VOIDED'
                        AND c.closed_at >= t.performed_at
                      WHERE p.id = t.ref_id AND p.clinic_id = t.clinic_id
                      /* rx:gom-ca-lich-su: thuốc đã giao của dòng đã đính chính */)
            THEN 'HUY_THU'
        WHEN EXISTS (SELECT 1 FROM public.inventory_txn x
                      WHERE x.reverses_txn_id = t.id
                        AND x.txn_type = 'DISPENSE_REVERSAL')
            THEN 'HOAN_TAC_GIAO'
        END
      FROM public.inventory_txn t
     WHERE t.id = p_dispense AND t.clinic_id = p_clinic AND t.txn_type = 'DISPENSE'
$$;

CREATE OR REPLACE FUNCTION public.phieu_kho_go_tra_hop_le()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    giao uuid;
BEGIN
    FOR giao IN
        SELECT DISTINCT r.original_dispense_txn_id FROM public.drug_return r
         WHERE r.clinic_id = NEW.clinic_id AND r.phieu_kho_id = NEW.hoan_tac_cua
         ORDER BY 1
    LOOP
        PERFORM 1 FROM public.inventory_txn
          WHERE id = giao AND clinic_id = NEW.clinic_id FOR UPDATE;
        IF public.lan_giao_da_dong(NEW.clinic_id, giao) IS NOT NULL THEN
            RAISE EXCEPTION 'Lần giao đã hoàn tác hoặc lần thu đã huỷ — không gỡ phiếu khách trả'
                USING ERRCODE = 'check_violation';
        END IF;
    END LOOP;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_phieu_kho_go_tra_hop_le ON public.phieu_kho;
CREATE TRIGGER trg_phieu_kho_go_tra_hop_le
    BEFORE INSERT ON public.phieu_kho
    FOR EACH ROW WHEN (NEW.loai = 'HOAN' AND NEW.hoan_tac_cua IS NOT NULL)
    EXECUTE FUNCTION public.phieu_kho_go_tra_hop_le();
