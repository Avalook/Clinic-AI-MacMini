-- Khách trả thuốc ở Kho → Nhập thuốc (Tuyền duyệt 03/12/2026,
-- docs/KE-HOACH-KHACH-TRA-THUOC.md).
--
-- 1. Phiếu kho loại HOAN (mã HT-<cơ sở>-0001): một lần khách trả = một phiếu; mỗi dòng
--    là một `drug_return` trỏ phiếu. Hoàn tác = phiếu HOAN mới `hoan_tac_cua` phiếu gốc
--    (mỗi phiếu một lần — `uq_phieu_kho_hoan_tac_cua` đã có).
-- 2. Sổ tiền trả lại khách `tien_hoan_thuoc` — CHỈ GHI, chưa trừ vào quỹ / báo cáo nào
--    (Tuyền 03/12). Hoàn tác ghi dòng âm, không sửa dòng cũ.
-- 3. "Đã trả bao nhiêu của lần giao này" = MỘT hàm `so_da_tra` (bỏ lần trả đã hoàn tác)
--    — trigger gác và các truy vấn dịch vụ cùng gọi.
--
-- Hoàn tác migration (chưa có dữ liệu thật): DROP TABLE public.tien_hoan_thuoc;
--   ALTER TABLE public.drug_return DROP COLUMN phieu_kho_id;
--   ALTER TABLE public.phieu_kho DROP COLUMN noi_ve, DROP COLUMN clinic_patient_id;
--   chạy lại định nghĩa ràng buộc / hàm ở 20261101100000_kho_quay_that.sql.

-- ── 1. Phiếu HOAN ────────────────────────────────────────────────────────
ALTER TABLE public.phieu_kho DROP CONSTRAINT IF EXISTS phieu_kho_loai_check;
ALTER TABLE public.phieu_kho ADD CONSTRAINT phieu_kho_loai_check
    CHECK (loai IN ('NHAP', 'KIEM', 'CHUYEN', 'HOAN'));

ALTER TABLE public.phieu_kho
    ADD COLUMN IF NOT EXISTS noi_ve text,
    ADD COLUMN IF NOT EXISTS clinic_patient_id uuid;

ALTER TABLE public.phieu_kho DROP CONSTRAINT IF EXISTS phieu_kho_chuyen_du_bo;
ALTER TABLE public.phieu_kho ADD CONSTRAINT phieu_kho_chuyen_du_bo CHECK (
    CASE loai
        WHEN 'CHUYEN' THEN huong IN ('KHO_QUAY', 'QUAY_KHO')
        WHEN 'KIEM' THEN huong IS NULL
        -- noi_ve NULL = cơ sở chưa tách kho / quầy.
        WHEN 'HOAN' THEN huong IS NULL AND clinic_patient_id IS NOT NULL
             AND length(btrim(coalesce(ly_do, ''))) >= 3
        ELSE huong IS NULL AND ly_do IS NULL AND hoan_tac_cua IS NULL
    END);
ALTER TABLE public.phieu_kho DROP CONSTRAINT IF EXISTS phieu_kho_noi_ve_hop_le;
ALTER TABLE public.phieu_kho ADD CONSTRAINT phieu_kho_noi_ve_hop_le CHECK (
    (loai = 'HOAN' OR (noi_ve IS NULL AND clinic_patient_id IS NULL))
    AND (noi_ve IS NULL OR noi_ve IN ('QUAY', 'KHO')));

ALTER TABLE public.drug_return ADD COLUMN IF NOT EXISTS phieu_kho_id uuid
    REFERENCES public.phieu_kho(id) ON DELETE RESTRICT;
CREATE INDEX IF NOT EXISTS idx_drug_return_phieu
    ON public.drug_return (phieu_kho_id) WHERE phieu_kho_id IS NOT NULL;

-- ── 2. Một câu hỏi — một hàm: đã trả bao nhiêu của một lần giao ─────────────
CREATE OR REPLACE FUNCTION public.so_da_tra(p_clinic uuid, p_dispense uuid)
RETURNS numeric LANGUAGE sql STABLE AS $$
    SELECT coalesce(sum(r.returned_qty), 0)
      FROM public.drug_return r
     WHERE r.clinic_id = p_clinic AND r.original_dispense_txn_id = p_dispense
       AND NOT EXISTS (SELECT 1 FROM public.phieu_kho h
                        WHERE h.hoan_tac_cua = r.phieu_kho_id)
$$;

-- Lượt khám có phiếu hoàn thuốc CÒN HIỆU LỰC không — nút "Phiếu hoàn thuốc" ở màn
-- Khách hàng và dịch vụ đọc phiếu cùng gọi.
CREATE OR REPLACE FUNCTION public.co_phieu_hoan(p_clinic uuid, p_visit uuid)
RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.drug_return r
         WHERE r.clinic_id = p_clinic AND r.visit_id = p_visit
           AND r.phieu_kho_id IS NOT NULL
           AND NOT EXISTS (SELECT 1 FROM public.phieu_kho h
                            WHERE h.hoan_tac_cua = r.phieu_kho_id))
$$;

-- Trigger gác: như 20261101100000 (nhánh UPDATE / DELETE giữ nguyên), chỉ đổi cách đếm
-- "đã trả" sang `so_da_tra` để trả lại được sau khi hoàn tác một lần ghi nhầm.
CREATE OR REPLACE FUNCTION public.drug_return_guard()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    xuat record;
    da_tra numeric;
    cot_xu_ly text[] := ARRAY['disposition', 'disposition_by', 'disposition_at',
                              'disposition_reason', 'disposition_txn_id'];
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'drug_return: không xoá lần khách trả thuốc'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF TG_OP = 'UPDATE' THEN
        IF OLD.disposition IS NOT NULL THEN
            RAISE EXCEPTION 'drug_return: lần trả này đã xử lý (%) — không sửa lại', OLD.disposition
                USING ERRCODE = 'insufficient_privilege';
        END IF;
        IF NEW.disposition IS NULL OR NEW.disposition NOT IN ('BAN_LAI', 'HUY') THEN
            RAISE EXCEPTION 'drug_return: quyết định xử lý phải là BAN_LAI hoặc HUY'
                USING ERRCODE = 'check_violation';
        END IF;
        IF (to_jsonb(NEW) - cot_xu_ly) IS DISTINCT FROM (to_jsonb(OLD) - cot_xu_ly) THEN
            RAISE EXCEPTION 'drug_return: chỉ được đặt quyết định xử lý, không sửa cột khác'
                USING ERRCODE = 'insufficient_privilege';
        END IF;
        IF NOT EXISTS (SELECT 1 FROM public.clinic_membership m
                        WHERE m.clinic_id = NEW.clinic_id AND m.staff_id = NEW.disposition_by
                          AND m.is_active) THEN
            RAISE EXCEPTION 'drug_return: người quyết không thuộc phòng khám'
                USING ERRCODE = 'check_violation';
        END IF;
        IF NEW.disposition = 'HUY' AND NOT EXISTS (
            SELECT 1 FROM public.inventory_txn t
             WHERE t.id = NEW.disposition_txn_id
               AND t.clinic_id = NEW.clinic_id
               AND t.drug_batch_id = NEW.drug_batch_id
               AND t.txn_type = 'DISCARD'
               AND t.quantity = -NEW.returned_qty
               AND t.ref_type = 'drug_return'
               AND t.ref_id = NEW.id
        ) THEN
            RAISE EXCEPTION 'drug_return: HUY phải trỏ đúng DISCARD đủ số lượng của lần trả'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    SELECT * INTO xuat FROM public.inventory_txn
     WHERE id = NEW.original_dispense_txn_id AND clinic_id = NEW.clinic_id
     FOR UPDATE;
    IF xuat.txn_type IS DISTINCT FROM 'DISPENSE'
       OR xuat.ref_id IS DISTINCT FROM NEW.prescription_id
       OR xuat.allocation_id IS DISTINCT FROM NEW.allocation_id
       OR NEW.disposition IS NOT NULL
       OR NOT EXISTS (SELECT 1 FROM public.prescription r
                       WHERE r.id = NEW.prescription_id AND r.clinic_id = NEW.clinic_id
                         AND r.visit_id = NEW.visit_id) THEN
        RAISE EXCEPTION 'Khách trả thuốc phải trỏ đúng DISPENSE gốc của dòng đơn'
            USING ERRCODE = 'check_violation';
    END IF;
    da_tra := public.so_da_tra(NEW.clinic_id, NEW.original_dispense_txn_id);
    IF EXISTS (SELECT 1 FROM public.inventory_txn x
                WHERE x.txn_type = 'DISPENSE_REVERSAL'
                  AND x.reverses_txn_id = NEW.original_dispense_txn_id) THEN
        RAISE EXCEPTION 'Lần giao này đã hoàn tác — không ghi khách trả được'
            USING ERRCODE = 'check_violation';
    END IF;
    IF da_tra + NEW.returned_qty > -xuat.quantity THEN
        RAISE EXCEPTION 'Trả vượt số đã xuất (% + % > %)',
            da_tra, NEW.returned_qty, -xuat.quantity
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;

-- ── 3. Sổ tiền trả lại khách ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS public.tien_hoan_thuoc (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    clinic_id       uuid NOT NULL REFERENCES public.clinic(id) ON DELETE RESTRICT,
    phieu_kho_id    uuid NOT NULL REFERENCES public.phieu_kho(id) ON DELETE RESTRICT,
    drug_return_id  uuid NOT NULL REFERENCES public.drug_return(id) ON DELETE RESTRICT,
    -- Dòng hoá đơn đã thu tiền thuốc này (NULL = dòng chưa thu / không tìm thấy lần thu).
    payment_bill_line_id uuid,
    -- Số lượng theo ĐƠN VỊ ĐÃ BÁN của dòng (âm ở dòng hoàn tác).
    so_luong_ban    numeric(14, 6) NOT NULL,
    -- VND. Dương = phòng khám nợ khách; dòng hoàn tác = số âm của dòng gốc.
    so_tien         numeric(12, 0) NOT NULL,
    tao_boi         uuid NOT NULL REFERENCES public.staff(id) ON DELETE RESTRICT,
    tao_luc         timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_tien_hoan_thuoc_phieu_dong UNIQUE (phieu_kho_id, drug_return_id)
);
CREATE INDEX IF NOT EXISTS tien_hoan_thuoc_theo_dong
    ON public.tien_hoan_thuoc (clinic_id, payment_bill_line_id)
    WHERE payment_bill_line_id IS NOT NULL;

COMMENT ON TABLE public.tien_hoan_thuoc IS
    'Tiền trả lại khách khi khách trả thuốc (03/12/2026). Chỉ ghi, chưa trừ vào quỹ / báo cáo nào. Hoàn tác = dòng âm của phiếu hoàn tác.';

CREATE OR REPLACE FUNCTION public.tien_hoan_thuoc_chi_them()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'tien_hoan_thuoc: chỉ thêm — hoàn tác bằng phiếu hoàn tác'
        USING ERRCODE = 'insufficient_privilege';
END $$;
DROP TRIGGER IF EXISTS trg_tien_hoan_thuoc_chi_them ON public.tien_hoan_thuoc;
CREATE TRIGGER trg_tien_hoan_thuoc_chi_them
    BEFORE UPDATE OR DELETE ON public.tien_hoan_thuoc
    FOR EACH ROW EXECUTE FUNCTION public.tien_hoan_thuoc_chi_them();

ALTER TABLE public.tien_hoan_thuoc ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tien_hoan_thuoc_select_own_clinic ON public.tien_hoan_thuoc;
CREATE POLICY tien_hoan_thuoc_select_own_clinic
    ON public.tien_hoan_thuoc FOR SELECT TO authenticated
    USING (clinic_id IN (SELECT public.current_clinic_ids()));

GRANT SELECT, INSERT ON public.tien_hoan_thuoc TO service_role;
GRANT SELECT ON public.tien_hoan_thuoc TO authenticated;
