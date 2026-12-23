-- KHOÁ NGOẠI CÒN THIẾU CỦA BẢNG TIỀN (22/12/2026, tài chính chặng 6).
--
-- Kế hoạch tài chính mục 3.1: ba cột trỏ tới lượt / lần thu / dòng phiếu mà không
-- có khoá ngoại — xoá hay gõ sai mã thì dòng tiền mồ côi, không ai biết:
--   payment_bill_line (clinic_id, visit_id) → visit
--   tien_hoan_thuoc   payment_bill_line_id  → payment_bill_line
--   vat_tu_ban        (payment_cycle_id, clinic_id) → payment_cycle
-- `payment_bill_line.source_id` là text đa hình (dịch vụ / thuốc / phụ thu…) nên
-- không gắn khoá ngoại được — để nguyên.
--
-- AN TOÀN VỚI DỮ LIỆU CŨ: thêm `NOT VALID` (Postgres ép ngay cho dòng MỚI, không
-- quét dòng cũ), rồi thử VALIDATE. Có dòng cũ mồ côi thì VALIDATE hỏng → giữ NOT
-- VALID, in NOTICE số dòng mồ côi; KHÔNG sửa / xoá dữ liệu cũ ở đây (cổng 2 — Tuyền
-- quyết). Chạy lại được.

DO $$
DECLARE
    k record;
    n bigint;
BEGIN
    FOR k IN
        SELECT * FROM (VALUES
            ('payment_bill_line', 'payment_bill_line_visit_fk',
             'FOREIGN KEY (clinic_id, visit_id) REFERENCES public.visit (clinic_id, visit_id) ON DELETE RESTRICT',
             'SELECT count(*) FROM public.payment_bill_line x WHERE NOT EXISTS (SELECT 1 FROM public.visit v WHERE v.clinic_id = x.clinic_id AND v.visit_id = x.visit_id)'),
            ('tien_hoan_thuoc', 'tien_hoan_thuoc_bill_line_fk',
             'FOREIGN KEY (payment_bill_line_id) REFERENCES public.payment_bill_line (id) ON DELETE RESTRICT',
             'SELECT count(*) FROM public.tien_hoan_thuoc x WHERE x.payment_bill_line_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM public.payment_bill_line b WHERE b.id = x.payment_bill_line_id)'),
            ('vat_tu_ban', 'vat_tu_ban_payment_cycle_fk',
             'FOREIGN KEY (payment_cycle_id, clinic_id) REFERENCES public.payment_cycle (payment_cycle_id, clinic_id) ON DELETE RESTRICT',
             'SELECT count(*) FROM public.vat_tu_ban x WHERE x.payment_cycle_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM public.payment_cycle c WHERE c.payment_cycle_id = x.payment_cycle_id AND c.clinic_id = x.clinic_id)')
        ) AS t(bang, ten, dinh_nghia, dem_mo_coi)
    LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = k.ten) THEN
            EXECUTE format('ALTER TABLE public.%I ADD CONSTRAINT %I %s NOT VALID',
                           k.bang, k.ten, k.dinh_nghia);
        END IF;
        IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = k.ten AND NOT convalidated) THEN
            EXECUTE k.dem_mo_coi INTO n;
            IF n = 0 THEN
                EXECUTE format('ALTER TABLE public.%I VALIDATE CONSTRAINT %I', k.bang, k.ten);
            ELSE
                RAISE NOTICE '% có % dòng cũ mồ côi — khoá % giữ NOT VALID (chỉ ép dòng mới)',
                    k.bang, n, k.ten;
            END IF;
        END IF;
    END LOOP;
END $$;
