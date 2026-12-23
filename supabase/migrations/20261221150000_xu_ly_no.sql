-- Quản lý xử lý nợ (kế hoạch tài chính chặng 3b, mục 4.6, M14 — Tuyền chốt 21/12).
--
--   1. Khối + quyền `accounting.debt.manage` (khối `xu_ly_no_vi`): mặc định chỉ
--      Quản lý (khớp permissions/quyen_tai_chinh.py, KHOI_CHI_QUAN_LY).
--   2. `xoa_no`: mỗi lần quản lý xoá nợ của một lượt = một dòng SỰ VIỆC (ai, lúc nào,
--      bao nhiêu, vì sao). Khôi phục = đóng dòng (khoi_phuc_luc/boi/ly_do), không xoá.
--      Số dư nợ sau xoá TÍNH RA ở sổ nghĩa vụ (`nghia_vu.ap_xoa_no`).
--   3. `nhac_no_cai_dat`: số ngày nhắc nợ; mỗi lần đổi một dòng mới (dòng mới nhất
--      là số đang dùng, dòng trước là số cũ) — không UPDATE.
--
-- Chạy lại được (IF NOT EXISTS / ON CONFLICT / CREATE OR REPLACE), không BEGIN/COMMIT.

-- ── 1. Khối + quyền ──────────────────────────────────────────────────────────
INSERT INTO public.work_pack (ma, ten, module, mo_ta) VALUES
    ('xu_ly_no_vi', 'Nợ và ví khách', 'accounting',
     'Xoá / khôi phục nợ, hoàn tiền ví, đặt số ngày nhắc nợ — mặc định Quản lý')
ON CONFLICT (ma) DO NOTHING;

INSERT INTO public.capability (ma, ten, work_pack, module, rui_ro, chung_chi_lam_sang) VALUES
    ('accounting.debt.manage',
     'Xử lý nợ và ví của khách (xoá / khôi phục nợ, hoàn ví, số ngày nhắc)',
     'xu_ly_no_vi', 'accounting', 'financial', false)
ON CONFLICT (ma) DO NOTHING;

UPDATE public.quyen_preset p
   SET khoi = (SELECT array_agg(DISTINCT k ORDER BY k)
                 FROM unnest(p.khoi || ARRAY['xu_ly_no_vi']) AS k)
 WHERE p.he_thong
   AND p.ma = 'MANAGEMENT'
   AND NOT (p.khoi @> ARRAY['xu_ly_no_vi']);

INSERT INTO public.capability_grant
    (clinic_id, staff_id, capability, scope_type, scope_id, tu_khoi, tu_preset, ly_do)
SELECT DISTINCT m.clinic_id, m.staff_id, 'accounting.debt.manage', 'CLINIC', NULL::uuid,
       'xu_ly_no_vi', m.role, 'Lego Nợ và ví khách (Tuyền 21/12/2026, M14) — Quản lý'
  FROM public.clinic_membership m
  JOIN public.staff s ON s.id = m.staff_id AND s.is_active
 WHERE m.is_active AND m.role = 'MANAGEMENT'
ON CONFLICT DO NOTHING;

-- ── 2. Xoá nợ ────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS public.xoa_no (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    clinic_id         uuid NOT NULL REFERENCES public.clinic (id) ON DELETE RESTRICT,
    clinic_patient_id uuid NOT NULL
                           REFERENCES public.patient (clinic_patient_id)
                           ON DELETE RESTRICT,
    visit_id          uuid NOT NULL,
    -- Nợ của lượt lúc bấm xoá (chụp để đọc lại; số có hiệu lực tính ở sổ).
    so_tien           numeric(12, 0) NOT NULL CHECK (so_tien > 0),
    ly_do             text NOT NULL CHECK (char_length(btrim(ly_do)) BETWEEN 5 AND 500),
    boi               uuid NOT NULL REFERENCES public.staff (id),
    luc               timestamptz NOT NULL DEFAULT now(),
    khoi_phuc_luc     timestamptz,
    khoi_phuc_boi     uuid REFERENCES public.staff (id),
    ly_do_khoi_phuc   text CHECK (
                          ly_do_khoi_phuc IS NULL
                          OR char_length(btrim(ly_do_khoi_phuc)) BETWEEN 5 AND 500),
    CONSTRAINT xoa_no_khoi_phuc_du CHECK (
        (khoi_phuc_luc IS NULL) = (khoi_phuc_boi IS NULL)
        AND (khoi_phuc_luc IS NULL) = (ly_do_khoi_phuc IS NULL)),
    CONSTRAINT xoa_no_luot_fk FOREIGN KEY (clinic_id, visit_id)
        REFERENCES public.visit (clinic_id, visit_id) ON DELETE RESTRICT
);

-- Một lượt một lần xoá còn hiệu lực: hai người bấm cùng lúc thì một người thắng.
CREATE UNIQUE INDEX IF NOT EXISTS ux_xoa_no_luot_con_hieu_luc
    ON public.xoa_no (clinic_id, visit_id) WHERE khoi_phuc_luc IS NULL;
CREATE INDEX IF NOT EXISTS ix_xoa_no_luc ON public.xoa_no (clinic_id, luc DESC);

COMMENT ON TABLE public.xoa_no IS
'Quản lý xoá nợ của một lượt (21/12/2026, M14). Khôi phục = đóng dòng, không xoá. '
'Doanh thu không đổi; khách nợ giảm, "Nợ đã xoá" tăng (so_nghia_vu.so_du_no_da_xoa).';

-- Chỉ được ĐÓNG dòng một lần (điền ba cột khôi phục); mọi cột khác giữ nguyên, không xoá.
CREATE OR REPLACE FUNCTION public.xoa_no_chi_dong()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'xoa_no: không xoá dòng — khôi phục nợ bằng lệnh khôi phục'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF OLD.khoi_phuc_luc IS NOT NULL
       OR (NEW.id, NEW.clinic_id, NEW.clinic_patient_id, NEW.visit_id, NEW.so_tien,
           NEW.ly_do, NEW.boi, NEW.luc)
          IS DISTINCT FROM
          (OLD.id, OLD.clinic_id, OLD.clinic_patient_id, OLD.visit_id, OLD.so_tien,
           OLD.ly_do, OLD.boi, OLD.luc)
    THEN
        RAISE EXCEPTION 'xoa_no: chỉ được đóng (khôi phục) một lần'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS trg_xoa_no_chi_dong ON public.xoa_no;
CREATE TRIGGER trg_xoa_no_chi_dong
    BEFORE UPDATE OR DELETE ON public.xoa_no
    FOR EACH ROW EXECUTE FUNCTION public.xoa_no_chi_dong();

ALTER TABLE public.xoa_no ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS xoa_no_select_own_clinic ON public.xoa_no;
CREATE POLICY xoa_no_select_own_clinic ON public.xoa_no
    FOR SELECT TO service_role
    USING (clinic_id IN (SELECT current_clinic_ids()));
GRANT SELECT, INSERT, UPDATE ON public.xoa_no TO service_role;

-- ── 3. Số ngày nhắc nợ ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS public.nhac_no_cai_dat (
    id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    seq       bigint GENERATED ALWAYS AS IDENTITY,
    clinic_id uuid NOT NULL REFERENCES public.clinic (id) ON DELETE RESTRICT,
    so_ngay   integer NOT NULL CHECK (so_ngay BETWEEN 1 AND 365),
    boi       uuid NOT NULL REFERENCES public.staff (id),
    luc       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_nhac_no_cai_dat ON public.nhac_no_cai_dat (clinic_id, seq DESC);
COMMENT ON TABLE public.nhac_no_cai_dat IS
'Số ngày nhắc nợ (21/12/2026, M14): dòng mới nhất là số đang dùng, chưa có dòng = 30. '
'Mỗi lần đổi một dòng — dòng trước là số cũ.';

CREATE OR REPLACE FUNCTION public.nhac_no_cai_dat_chi_them()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'nhac_no_cai_dat: chỉ thêm — đổi số bằng một dòng mới'
        USING ERRCODE = 'insufficient_privilege';
END $$;
DROP TRIGGER IF EXISTS trg_nhac_no_cai_dat_chi_them ON public.nhac_no_cai_dat;
CREATE TRIGGER trg_nhac_no_cai_dat_chi_them
    BEFORE UPDATE OR DELETE ON public.nhac_no_cai_dat
    FOR EACH ROW EXECUTE FUNCTION public.nhac_no_cai_dat_chi_them();

ALTER TABLE public.nhac_no_cai_dat ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS nhac_no_cai_dat_select_own_clinic ON public.nhac_no_cai_dat;
CREATE POLICY nhac_no_cai_dat_select_own_clinic ON public.nhac_no_cai_dat
    FOR SELECT TO service_role
    USING (clinic_id IN (SELECT current_clinic_ids()));
GRANT SELECT, INSERT ON public.nhac_no_cai_dat TO service_role;
