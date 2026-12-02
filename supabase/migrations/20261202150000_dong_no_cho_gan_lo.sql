-- Đóng nợ "đã giao, chưa gắn lô" (Tuyền chốt 02/12/2026, cách B).
--
-- Trước 30/11 thu tiền thuốc thiếu hàng vẫn giao và ghi `thuoc_giao_chua_gan_lo`.
-- Prod còn 19 dòng (18 Androgel gói = 84 gói, 1 Dermolivo gel): khách đã mang thuốc
-- về, tiền đã thu, nhưng không truy được lô — không bắt nhân viên gán lô bịa. Để
-- nguyên thì máy cứ trừ 84 gói khỏi mọi lô Androgel nhập sau (hiện "hết hàng" dù kệ
-- có thuốc) và kiểm ca cộng bù mãi.
--
-- "Đóng nợ" = SỰ VIỆC có người/lúc/lý do (luật 4: không xoá, không sửa số đã giao):
-- dòng đơn giữ `dispensed_qty`, không ghi sổ kho; máy thôi coi dòng là nợ. Hàng
-- Androgel thật đã được trừ bằng lệnh huỷ 84 gói ngày 30/11 của trưởng ca.
--
-- 1. Cột đóng nợ + CHECK: chỉ đóng dòng chưa gán lô, chưa huỷ, có lý do.
-- 2. View `thuoc_giao_no_mo` = MỘT định nghĩa "nợ đang mở" cho mọi chỗ đọc.
-- 3. Gác `lo_o_kho` (gac_ban_tu_quay) đọc view: dòng đã đóng không mở cửa giao từ kho.
-- 4. Đóng 19 dòng prod theo id (DB khác không có id này → 0 dòng).
--
-- Hoàn tác (mở lại đúng 19 dòng, máy tính nợ như trước):
--   UPDATE public.thuoc_giao_chua_gan_lo
--      SET dong_no_luc = NULL, dong_no_boi = NULL, dong_no_ly_do = NULL
--    WHERE dong_no_ly_do LIKE 'Đã bán, đã thu tiền, không truy được lô%';
-- Gỡ hẳn lược đồ: chạy lại hàm ở 20261116150000_giao_tu_kho_khi_quay_thieu.sql, rồi
--   DROP VIEW public.thuoc_giao_no_mo;
--   ALTER TABLE public.thuoc_giao_chua_gan_lo
--     DROP CONSTRAINT thuoc_giao_chua_gan_lo_dong_no_du_bo,
--     DROP COLUMN dong_no_luc, DROP COLUMN dong_no_boi, DROP COLUMN dong_no_ly_do;

-- ── 1. Cột đóng nợ ────────────────────────────────────────────────────────
ALTER TABLE public.thuoc_giao_chua_gan_lo
    ADD COLUMN IF NOT EXISTS dong_no_luc timestamptz,
    ADD COLUMN IF NOT EXISTS dong_no_boi uuid REFERENCES public.staff(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS dong_no_ly_do text;
ALTER TABLE public.thuoc_giao_chua_gan_lo
    DROP CONSTRAINT IF EXISTS thuoc_giao_chua_gan_lo_dong_no_du_bo;
ALTER TABLE public.thuoc_giao_chua_gan_lo
    ADD CONSTRAINT thuoc_giao_chua_gan_lo_dong_no_du_bo CHECK (
        (dong_no_luc IS NULL AND dong_no_boi IS NULL AND dong_no_ly_do IS NULL)
        OR (dong_no_luc IS NOT NULL
            AND drug_batch_id IS NULL AND huy_luc IS NULL
            AND length(btrim(coalesce(dong_no_ly_do, ''))) > 0));

-- ── 2. Nợ đang mở — một định nghĩa ────────────────────────────────────────
CREATE OR REPLACE VIEW public.thuoc_giao_no_mo WITH (security_invoker = true) AS
    SELECT * FROM public.thuoc_giao_chua_gan_lo
     WHERE drug_batch_id IS NULL AND huy_luc IS NULL AND dong_no_luc IS NULL;
GRANT SELECT ON public.thuoc_giao_no_mo TO service_role;

-- ── 3. Gác bán / giao từ KHO: đọc nợ đang mở qua view ─────────────────────
CREATE OR REPLACE FUNCTION public.gac_ban_tu_quay() RETURNS trigger
LANGUAGE plpgsql SET search_path = public AS $$
DECLARE lo record;
BEGIN
    IF NEW.txn_type NOT IN ('SALE', 'DISPENSE', 'RETURN_RECEIVED', 'CHUYEN_VAO') THEN
        RETURN NEW;
    END IF;
    SELECT noi_chua, expiry_date, drug_catalog_id, unit, location_id INTO lo FROM public.drug_batch
     WHERE id = NEW.drug_batch_id AND clinic_id = NEW.clinic_id;
    -- Không thấy lô (sai phòng khám / không tồn tại): để khoá ngoại và
    -- `inventory_txn_apply` từ chối bằng đúng câu của chúng, không đè bằng câu này.
    IF NOT FOUND THEN
        RETURN NEW;
    END IF;
    IF NEW.txn_type = 'CHUYEN_VAO' THEN
        IF lo.noi_chua = 'QUAY'
           AND lo.expiry_date < (now() AT TIME ZONE 'Asia/Ho_Chi_Minh')::date THEN
            RAISE EXCEPTION 'Lô đã hết hạn — không chuyển ra quầy.'
                USING ERRCODE = 'exclusion_violation', CONSTRAINT = 'lo_het_han_quay';
        END IF;
    ELSIF NEW.txn_type = 'RETURN_RECEIVED' AND lo.noi_chua = 'KHO'
          AND NEW.ref_type = 'drug_return'
          AND EXISTS (
            SELECT 1 FROM public.drug_return r
              JOIN public.inventory_txn x
                ON x.id = r.original_dispense_txn_id AND x.clinic_id = r.clinic_id
              JOIN public.prescription p
                ON p.id = r.prescription_id AND p.clinic_id = r.clinic_id
             WHERE r.id = NEW.ref_id AND r.clinic_id = NEW.clinic_id
               AND r.drug_batch_id = NEW.drug_batch_id
               AND r.returned_qty = NEW.quantity
               AND r.returned_qty > 0
               AND x.txn_type = 'DISPENSE' AND x.ref_type = 'prescription'
               AND x.ref_id = p.id AND x.drug_batch_id = NEW.drug_batch_id
               AND -x.quantity >= r.returned_qty
               AND p.drug_catalog_id = lo.drug_catalog_id
               AND coalesce(public.co_so_cua_luot(r.clinic_id, p.visit_id),
                            lo.location_id) = lo.location_id) THEN
        -- Trả về đúng lô đã giao từ kho, vẫn cách ly qua drug_return.disposition.
        RETURN NEW;
    ELSIF lo.noi_chua IS DISTINCT FROM 'QUAY'
          AND NOT (NEW.txn_type = 'DISPENSE'
                   AND NEW.ref_type = 'prescription'
                   AND (
                     EXISTS (
                       SELECT 1 FROM public.thuoc_giao_no_mo g
                         JOIN public.prescription p
                           ON p.id = g.prescription_id AND p.clinic_id = g.clinic_id
                        WHERE g.clinic_id = NEW.clinic_id
                          AND g.prescription_id = NEW.ref_id
                          AND g.drug_catalog_id = lo.drug_catalog_id
                          -- Dòng bán hộp, lô tính gói: so sau khi quy đổi. Đơn vị chưa
                          -- khai thì so thẳng như cũ. Sai số là phần làm tròn của sổ.
                          AND abs(coalesce(
                                  g.so_luong
                                  * public.he_so_don_vi(g.clinic_id, g.drug_catalog_id, p.unit)
                                  / public.he_so_don_vi(g.clinic_id, g.drug_catalog_id, lo.unit),
                                  g.so_luong) + NEW.quantity) <= 0.06
                          AND coalesce(public.co_so_cua_luot(g.clinic_id, p.visit_id),
                                       lo.location_id) = lo.location_id)
                     -- Quầy không đủ: lần giao tự chọn lô lấy phần còn lại ở kho.
                     -- coalesce: reason NULL thì cả biểu thức thành NULL và
                     -- ELSIF bỏ qua, tức là KHÔNG chặn — bẫy đã cắn lúc viết.
                     OR (coalesce(NEW.reason, '') = 'Quầy không đủ — lấy từ kho'
                         AND lo.noi_chua = 'KHO'
                         AND (lo.expiry_date IS NULL
                              OR lo.expiry_date >=
                                 (now() AT TIME ZONE 'Asia/Ho_Chi_Minh')::date)
                         AND EXISTS (
                           SELECT 1 FROM public.prescription p
                             JOIN public.payment_cycle c
                               ON c.clinic_id = p.clinic_id AND c.visit_id = p.visit_id
                              AND c.kind = 'thuoc' AND c.status = 'PAID'
                            WHERE p.id = NEW.ref_id AND p.clinic_id = NEW.clinic_id
                              AND p.drug_catalog_id = lo.drug_catalog_id
                              AND coalesce(public.co_so_cua_luot(p.clinic_id, p.visit_id),
                                           lo.location_id) = lo.location_id))
                   )) THEN
        RAISE EXCEPTION 'Lô này đang ở KHO — chuyển sang quầy rồi mới bán / giao.'
            USING ERRCODE = 'exclusion_violation', CONSTRAINT = 'lo_o_kho';
    END IF;
    RETURN NEW;
END
$$;

-- ── 4. Đóng 19 dòng prod (đọc prod 02/12/2026; DB khác: 0 dòng) ───────────
-- `dong_no_boi` để trống: migration không có người bấm; người quyết (Tuyền) ghi
-- trong lý do. Số dòng đã đóng in ra NOTICE — prod phải thấy 18 rồi 1.
DO $$
DECLARE n integer;
BEGIN
UPDATE public.thuoc_giao_chua_gan_lo
   SET dong_no_luc = now(),
       dong_no_ly_do = 'Đã bán, đã thu tiền, không truy được lô — hàng đã trừ bằng'
                       || ' lệnh huỷ 84 gói ngày 30/11 (Tuyền chốt 02/12/2026)'
 WHERE drug_batch_id IS NULL AND huy_luc IS NULL AND dong_no_luc IS NULL
   AND id IN (
       -- 13 dòng Androgel gói, script bù 20/11 11:20 (bán 14–19/11, chưa có lô)
       'ff200943-ad7e-4bc7-9d96-dcc6962c68af', '2cf2c8be-9af5-48ff-85f5-fe824681e5e2',
       '7bacf48b-2da5-401f-97a0-78db49d05eee', 'c2dd4c37-607b-4ac1-9e0e-abc70f37a9e0',
       'cd854ddf-2ef2-48df-907b-8f29a9e234ea', '1b3e545e-f843-4523-8115-470d0e1b3a45',
       '46e69f08-bacf-48fd-80b2-628e5525c002', '827cb116-5867-423a-80e9-3b30f72ef5ae',
       'e71e707d-d273-401e-b66e-1b352e9d74e5', '6764aa04-b03e-415c-81bd-12cb2a4f35a6',
       '053fc422-dbb1-42a3-8cb7-3a5d8e502db9', 'ae2e8b23-85a2-4412-a055-be5fc3198b09',
       '1bd24723-afcb-4b23-a039-afba2090ffcc',
       -- 5 dòng Androgel gói 28/11 tối (nợ cũ ăn mất hàng có thật)
       'e9f4b6ed-6f61-4fa1-8312-265ee4a6e5c1', '66c6fea1-f62d-42d1-adfd-6f41c9535c44',
       '23666a57-c734-4616-8466-07268b4ebb5a', 'c4e4d56e-672d-46f2-bbbd-b0a088c4a17b',
       '4bf3272e-5223-439a-80f7-767b5a3cdc7a');
GET DIAGNOSTICS n = ROW_COUNT;
RAISE NOTICE 'Đóng nợ Androgel gói: % dòng (prod kỳ vọng 18)', n;

UPDATE public.thuoc_giao_chua_gan_lo
   SET dong_no_luc = now(),
       dong_no_ly_do = 'Đã bán, đã thu tiền, không truy được lô — Dermolivo gel chưa'
                       || ' từng có lô trong kho (Tuyền chốt 02/12/2026)'
 WHERE drug_batch_id IS NULL AND huy_luc IS NULL AND dong_no_luc IS NULL
   AND id = '6be60124-2f59-463e-9e6c-692225188c3c';
GET DIAGNOSTICS n = ROW_COUNT;
RAISE NOTICE 'Đóng nợ Dermolivo gel: % dòng (prod kỳ vọng 1)', n;
END
$$;
