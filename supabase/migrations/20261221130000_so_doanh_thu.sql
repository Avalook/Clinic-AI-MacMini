-- Sổ doanh thu (kế hoạch tài chính chặng 2, docs/KE-HOACH-TAI-CHINH.md mục 4.2, 4.4).
--
-- Mỗi dòng = một lần GIÁ TRỊ GHI NHẬN của một nguồn đổi: chỉ định làm xong, phí khám
-- khi phiên khám hoàn tất, thuốc / vật tư lúc thu, buổi liệu trình làm xong. Ghi phần
-- CHÊNH so với dòng cuối của nguồn (khuôn sổ nợ `so_no`), ở giờ của sự kiện gây ra —
-- hoàn tác, khách trả lại, giảm giá sau là dòng đảo / giảm trừ ở NGÀY XẢY RA; ngày cũ
-- không bao giờ đổi số.
--
-- Nguồn khoá bằng (nguon_loai, nguon_id) — đúng cặp `payment_bill_line.source_type /
-- source_id` mà tiền đã dùng để nối (text, đa hình), nên không có khoá ngoại tới nguồn.
-- Kế hoạch phác ba cột uuid + CHECK một cột; đổi sang cặp này vì phí khám
-- (`exam-<lượt>-selected-<giá>`) và phụ thu không có bảng uuid riêng để trỏ.

CREATE TABLE IF NOT EXISTS public.so_doanh_thu (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    seq               bigint GENERATED ALWAYS AS IDENTITY,
    clinic_id         uuid NOT NULL REFERENCES public.clinic (id) ON DELETE RESTRICT,
    visit_id          uuid NOT NULL,
    clinic_patient_id uuid NOT NULL
                           REFERENCES public.patient (clinic_patient_id)
                           ON DELETE RESTRICT,
    nguon_loai        text NOT NULL CHECK (nguon_loai IN (
                          'service_order', 'phu_thu', 'exam', 'prescription', 'vat_tu')),
    nguon_id          text NOT NULL CHECK (nguon_id <> ''),
    nhom              text NOT NULL CHECK (nhom IN (
                          'KHAM', 'DICH_VU', 'THUOC', 'VAT_TU', 'LIEU_TRINH')),
    loai              text NOT NULL CHECK (loai IN (
                          'DAU_KY',      -- giá trị lúc bật sổ của nguồn có trước mốc
                          'GHI_NHAN',    -- từ 0 lên: làm xong / khám xong / thu thuốc
                          'DAO',         -- về 0: hoàn tác làm xong, huỷ phiếu thuốc…
                          'GIAM_TRU',    -- còn ghi nhận nhưng nhỏ đi: giảm giá, trả lại
                          'DIEU_CHINH')),-- còn ghi nhận và lớn lên
    -- Chênh lệch có dấu. Không có dòng 0đ.
    so_tien           numeric(12, 0) NOT NULL CHECK (so_tien <> 0),
    -- Giá trị ghi nhận của nguồn SAU dòng này (trigger ép = trước + so_tien).
    so_du_nguon       numeric(12, 0) NOT NULL CHECK (so_du_nguon >= 0),
    su_kien_id        uuid,
    su_kien_ten       text,
    boi               uuid REFERENCES public.staff (id),
    -- Giờ NGHIỆP VỤ (giờ sự kiện) — báo cáo chia ngày theo cột này.
    luc               timestamptz NOT NULL,
    ghi_luc           timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT so_doanh_thu_luot_fk FOREIGN KEY (clinic_id, visit_id)
        REFERENCES public.visit (clinic_id, visit_id) ON DELETE RESTRICT
);

-- Một sự kiện ghi một lần mỗi nguồn: tới hai lần vẫn ra một kết quả.
CREATE UNIQUE INDEX IF NOT EXISTS ux_so_doanh_thu_su_kien
    ON public.so_doanh_thu (clinic_id, su_kien_id, nguon_loai, nguon_id)
    WHERE su_kien_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_so_doanh_thu_luc ON public.so_doanh_thu (clinic_id, luc);
CREATE INDEX IF NOT EXISTS ix_so_doanh_thu_nguon
    ON public.so_doanh_thu (clinic_id, nguon_loai, nguon_id, seq DESC);
CREATE INDEX IF NOT EXISTS ix_so_doanh_thu_luot
    ON public.so_doanh_thu (clinic_id, visit_id);
CREATE INDEX IF NOT EXISTS ix_so_doanh_thu_khach
    ON public.so_doanh_thu (clinic_id, clinic_patient_id, luc);

COMMENT ON TABLE public.so_doanh_thu IS
'Sổ doanh thu (21/12/2026): mỗi dòng = chênh lệch giá trị ghi nhận của một nguồn + '
'giá trị sau. Chỉ thêm. Luật giá trị: services/tai_chinh/gia_tri.py.';

CREATE OR REPLACE FUNCTION public.so_doanh_thu_kiem_so_du()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    truoc numeric(12, 0);
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext(
        'so_doanh_thu:' || NEW.clinic_id || ':' || NEW.nguon_loai || ':' || NEW.nguon_id));
    SELECT so_du_nguon INTO truoc FROM public.so_doanh_thu
     WHERE clinic_id = NEW.clinic_id AND nguon_loai = NEW.nguon_loai
       AND nguon_id = NEW.nguon_id
     ORDER BY seq DESC LIMIT 1;
    IF coalesce(truoc, 0) + NEW.so_tien <> NEW.so_du_nguon THEN
        RAISE EXCEPTION 'so_doanh_thu: giá trị lệch (trước %, chênh %, sau %)',
            coalesce(truoc, 0), NEW.so_tien, NEW.so_du_nguon
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS trg_so_doanh_thu_kiem_so_du ON public.so_doanh_thu;
CREATE TRIGGER trg_so_doanh_thu_kiem_so_du
    BEFORE INSERT ON public.so_doanh_thu
    FOR EACH ROW EXECUTE FUNCTION public.so_doanh_thu_kiem_so_du();

CREATE OR REPLACE FUNCTION public.so_doanh_thu_chi_them()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'so_doanh_thu: sổ chỉ thêm — sửa bằng một dòng chênh lệch mới'
        USING ERRCODE = 'insufficient_privilege';
END $$;
DROP TRIGGER IF EXISTS trg_so_doanh_thu_chi_them ON public.so_doanh_thu;
CREATE TRIGGER trg_so_doanh_thu_chi_them
    BEFORE UPDATE OR DELETE ON public.so_doanh_thu
    FOR EACH ROW EXECUTE FUNCTION public.so_doanh_thu_chi_them();
DROP TRIGGER IF EXISTS trg_so_doanh_thu_khong_truncate ON public.so_doanh_thu;
CREATE TRIGGER trg_so_doanh_thu_khong_truncate
    BEFORE TRUNCATE ON public.so_doanh_thu
    FOR EACH STATEMENT EXECUTE FUNCTION public.so_doanh_thu_chi_them();

ALTER TABLE public.so_doanh_thu ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS so_doanh_thu_select_own_clinic ON public.so_doanh_thu;
CREATE POLICY so_doanh_thu_select_own_clinic ON public.so_doanh_thu
    FOR SELECT TO service_role
    USING (clinic_id IN (SELECT current_clinic_ids()));
GRANT SELECT, INSERT ON public.so_doanh_thu TO service_role;

-- Mốc bật sổ tài chính (M4) — chung cho sổ doanh thu và sổ nghĩa vụ: phần của lượt
-- mở TRƯỚC mốc, lần đầu chạm tới thì dòng đầu là DAU_KY (số đang có), không tính vào
-- phát sinh ngày chạm. Phòng khám thêm sau migration không có dòng mốc = không có gì
-- trước mốc.
CREATE TABLE IF NOT EXISTS public.tai_chinh_moc (
    clinic_id uuid PRIMARY KEY REFERENCES public.clinic (id) ON DELETE RESTRICT,
    bat_dau   timestamptz NOT NULL DEFAULT now()
);
INSERT INTO public.tai_chinh_moc (clinic_id)
SELECT id FROM public.clinic
ON CONFLICT (clinic_id) DO NOTHING;
ALTER TABLE public.tai_chinh_moc ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tai_chinh_moc_select_own_clinic ON public.tai_chinh_moc;
CREATE POLICY tai_chinh_moc_select_own_clinic ON public.tai_chinh_moc
    FOR SELECT TO service_role
    USING (clinic_id IN (SELECT current_clinic_ids()));
GRANT SELECT ON public.tai_chinh_moc TO service_role;
