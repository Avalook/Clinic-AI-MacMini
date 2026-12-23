-- Sổ nghĩa vụ (kế hoạch tài chính chặng 3, docs/KE-HOACH-TAI-CHINH.md mục 4.2, 4.5).
--
-- Bốn số dư giữa khách và phòng khám: VÍ (tiền khách để lại, dùng được lần sau),
-- NHẬN TRƯỚC (đã trả cho việc chưa làm), CHỜ HOÀN (đã hứa trả, chưa chi) — ba khoản
-- phòng khám nợ khách; KHÁCH NỢ (đã làm mà chưa trả).
--
-- Mỗi dòng = một lần số dư của MỘT PHẦN của khách đổi; ghi phần chênh ở giờ sự kiện
-- (khuôn sổ nợ / sổ doanh thu). Phần (`phan`):
--   luot:<visit_id>         mọi nguồn tiền của một lượt
--   lieu_trinh:<id>         tiền trả trước của một liệu trình
--   vi                      ví chung của khách (dùng ví, hoàn ví — chặng 3c)
-- Số dư của khách tại một giờ = cộng dòng cuối trước giờ ấy của từng phần. Chia phần
-- để mỗi sự kiện chỉ tính lại phần nó chạm (tính một lượt = tính lại hoá đơn lượt ấy).
-- Ví của từng phần ≥ 0, riêng phần `vi` âm được (dùng ví trừ ở đây, tiền nằm ở phần
-- lượt cũ); ví của khách ≥ 0 do lệnh dùng ví ép lúc thu.

CREATE TABLE IF NOT EXISTS public.so_nghia_vu (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    seq                bigint GENERATED ALWAYS AS IDENTITY,
    clinic_id          uuid NOT NULL REFERENCES public.clinic (id) ON DELETE RESTRICT,
    clinic_patient_id  uuid NOT NULL
                            REFERENCES public.patient (clinic_patient_id)
                            ON DELETE RESTRICT,
    phan               text NOT NULL CHECK (
                           phan = 'vi'
                           OR phan ~ '^(luot|lieu_trinh):[0-9a-f-]{36}$'),
    -- Lượt của phần `luot:` (để nối, lọc cơ sở); null với phần khác.
    visit_id           uuid,
    loai               text NOT NULL CHECK (loai IN (
                           'DAU_KY',        -- số dư lúc bật sổ của phần có trước mốc
                           'THU',           -- thu tiền
                           'HUY_PHIEU',     -- hoàn tác lần thu
                           'HOAN',          -- phiếu hoàn lập / chi / đóng
                           'LAM_XONG',      -- làm xong, khám xong, giao thuốc
                           'BO_DICH_VU',    -- bỏ, không làm, hoàn tác làm xong
                           'TRA_THUOC',     -- khách trả thuốc
                           'LIEU_TRINH',    -- liệu trình trả trước / dừng / sửa
                           'DUNG_VI',       -- trả bằng ví (3c)
                           'HOAN_VI',       -- quản lý hoàn tiền ví (3c)
                           'XOA_NO',        -- quản lý xoá nợ (3b)
                           'KHOI_PHUC_NO',  -- lệnh bù của xoá nợ (3b)
                           'DOI_CHIEU')),   -- việc khác làm số dư đổi
    chenh_vi           numeric(12, 0) NOT NULL,
    chenh_nhan_truoc   numeric(12, 0) NOT NULL,
    chenh_cho_hoan     numeric(12, 0) NOT NULL,
    chenh_khach_no     numeric(12, 0) NOT NULL,
    -- Nợ quản lý đã xoá (còn hiệu lực) của phần — nợ bị xoá làm khách nợ giảm mà
    -- không có tiền vào; phương trình cân trừ phần tăng của số này (kế hoạch 4.6).
    chenh_no_da_xoa    numeric(12, 0) NOT NULL DEFAULT 0,
    so_du_vi           numeric(12, 0) NOT NULL,
    so_du_nhan_truoc   numeric(12, 0) NOT NULL CHECK (so_du_nhan_truoc >= 0),
    so_du_cho_hoan     numeric(12, 0) NOT NULL CHECK (so_du_cho_hoan >= 0),
    so_du_khach_no     numeric(12, 0) NOT NULL CHECK (so_du_khach_no >= 0),
    so_du_no_da_xoa    numeric(12, 0) NOT NULL DEFAULT 0 CHECK (so_du_no_da_xoa >= 0),
    su_kien_id         uuid,
    su_kien_ten        text,
    boi                uuid REFERENCES public.staff (id),
    -- Giờ NGHIỆP VỤ (giờ sự kiện) — đọc số dư tại một giờ theo cột này.
    luc                timestamptz NOT NULL,
    ghi_luc            timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT so_nghia_vu_co_chenh CHECK (
        chenh_vi <> 0 OR chenh_nhan_truoc <> 0 OR chenh_cho_hoan <> 0
        OR chenh_khach_no <> 0 OR chenh_no_da_xoa <> 0),
    CONSTRAINT so_nghia_vu_vi_phan CHECK (phan = 'vi' OR so_du_vi >= 0),
    CONSTRAINT so_nghia_vu_luot_di_cung CHECK (
        (phan LIKE 'luot:%') = (visit_id IS NOT NULL)),
    CONSTRAINT so_nghia_vu_luot_fk FOREIGN KEY (clinic_id, visit_id)
        REFERENCES public.visit (clinic_id, visit_id) ON DELETE RESTRICT
);

-- Một sự kiện ghi một lần mỗi phần: tới hai lần vẫn ra một kết quả.
CREATE UNIQUE INDEX IF NOT EXISTS ux_so_nghia_vu_su_kien
    ON public.so_nghia_vu (clinic_id, su_kien_id, clinic_patient_id, phan)
    WHERE su_kien_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_so_nghia_vu_phan
    ON public.so_nghia_vu (clinic_id, clinic_patient_id, phan, seq DESC);
CREATE INDEX IF NOT EXISTS ix_so_nghia_vu_khach_luc
    ON public.so_nghia_vu (clinic_id, clinic_patient_id, luc);
CREATE INDEX IF NOT EXISTS ix_so_nghia_vu_luc ON public.so_nghia_vu (clinic_id, luc);

COMMENT ON TABLE public.so_nghia_vu IS
'Sổ nghĩa vụ (21/12/2026): mỗi dòng = chênh lệch bốn số dư (ví, nhận trước, chờ hoàn, '
'khách nợ) của một phần của khách + số dư sau. Chỉ thêm. Luật: '
'services/tai_chinh/nghia_vu.py.';

CREATE OR REPLACE FUNCTION public.so_nghia_vu_kiem_so_du()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    t record;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext(
        'so_nghia_vu:' || NEW.clinic_id || ':' || NEW.clinic_patient_id || ':'
        || NEW.phan));
    SELECT so_du_vi, so_du_nhan_truoc, so_du_cho_hoan, so_du_khach_no,
           so_du_no_da_xoa INTO t
      FROM public.so_nghia_vu
     WHERE clinic_id = NEW.clinic_id AND clinic_patient_id = NEW.clinic_patient_id
       AND phan = NEW.phan
     ORDER BY seq DESC LIMIT 1;
    IF coalesce(t.so_du_vi, 0) + NEW.chenh_vi <> NEW.so_du_vi
       OR coalesce(t.so_du_nhan_truoc, 0) + NEW.chenh_nhan_truoc <> NEW.so_du_nhan_truoc
       OR coalesce(t.so_du_cho_hoan, 0) + NEW.chenh_cho_hoan <> NEW.so_du_cho_hoan
       OR coalesce(t.so_du_khach_no, 0) + NEW.chenh_khach_no <> NEW.so_du_khach_no
       OR coalesce(t.so_du_no_da_xoa, 0) + NEW.chenh_no_da_xoa <> NEW.so_du_no_da_xoa
    THEN
        RAISE EXCEPTION 'so_nghia_vu: số dư lệch ở phần %', NEW.phan
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS trg_so_nghia_vu_kiem_so_du ON public.so_nghia_vu;
CREATE TRIGGER trg_so_nghia_vu_kiem_so_du
    BEFORE INSERT ON public.so_nghia_vu
    FOR EACH ROW EXECUTE FUNCTION public.so_nghia_vu_kiem_so_du();

CREATE OR REPLACE FUNCTION public.so_nghia_vu_chi_them()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'so_nghia_vu: sổ chỉ thêm — sửa bằng một dòng chênh lệch mới'
        USING ERRCODE = 'insufficient_privilege';
END $$;
DROP TRIGGER IF EXISTS trg_so_nghia_vu_chi_them ON public.so_nghia_vu;
CREATE TRIGGER trg_so_nghia_vu_chi_them
    BEFORE UPDATE OR DELETE ON public.so_nghia_vu
    FOR EACH ROW EXECUTE FUNCTION public.so_nghia_vu_chi_them();
DROP TRIGGER IF EXISTS trg_so_nghia_vu_khong_truncate ON public.so_nghia_vu;
CREATE TRIGGER trg_so_nghia_vu_khong_truncate
    BEFORE TRUNCATE ON public.so_nghia_vu
    FOR EACH STATEMENT EXECUTE FUNCTION public.so_nghia_vu_chi_them();

ALTER TABLE public.so_nghia_vu ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS so_nghia_vu_select_own_clinic ON public.so_nghia_vu;
CREATE POLICY so_nghia_vu_select_own_clinic ON public.so_nghia_vu
    FOR SELECT TO service_role
    USING (clinic_id IN (SELECT current_clinic_ids()));
GRANT SELECT, INSERT ON public.so_nghia_vu TO service_role;
