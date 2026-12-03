-- PHIẾU BÁO LỖI CỦA NHÂN VIÊN (Tuyền 03/12/2026).
--
-- Nút nổi góc màn, có ở MỌI màn: nhân viên bấm, điền 3 câu (đang làm gì, khó ở
-- bước nào, ảnh hưởng ra sao), chọn mức độ, kèm ảnh/video. Thay form Notion
-- "Phiếu báo lỗi hệ thống" — dữ liệu ở lại trong hệ, xem ở Vận hành hệ thống.
--
-- 1. `phieu_bao_loi` — một lần gửi. Họ tên + vai là chữ NGƯỜI GỬI ĐỂ LẠI (điền
--    sẵn theo tài khoản, sửa được — có người báo hộ); AI THẬT SỰ gửi nằm ở
--    `gui_boi_staff_id`, lấy từ phiên đăng nhập, không lấy từ form.
-- 2. `phieu_bao_loi_xu_ly` — sổ xử lý CHỈ THÊM: mỗi lần quản lý đổi trạng thái
--    là một dòng. Trạng thái hiện tại = dòng mới nhất (không có dòng = 'moi').
--    Hoàn tác = thêm dòng trả về trạng thái trước; không UPDATE đè.
-- 3. `phieu_bao_loi_tep` — ảnh/video kèm phiếu. CÙNG bộ cột đẩy tệp với
--    `anh_chuyen_khoan` (ổ VPS trước → container day-tep đẩy sang Viettel CFS;
--    services/day_tep.py đọc bảng này qua BANG_TEP). Tối đa 20 tệp một phiếu,
--    ép ở đây bằng trigger giữ khoá dòng phiếu — hai lượt tải song song của
--    cùng một phiếu không lách được trần.
--
-- Cả ba bảng chỉ API đọc/ghi (service_role): phiếu có thể chứa ảnh màn hình có
-- tên/SĐT khách — không mở cho trình duyệt đọc thẳng.

-- ── 1. Phiếu ─────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS public.phieu_bao_loi (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    clinic_id        uuid NOT NULL REFERENCES public.clinic (id) ON DELETE RESTRICT,
    gui_boi_staff_id uuid NOT NULL REFERENCES public.staff (id) ON DELETE RESTRICT,
    gui_luc          timestamptz NOT NULL DEFAULT now(),
    ho_ten           text NOT NULL,
    vai_tro          text NOT NULL,
    dang_lam         text,
    kho_o_buoc       text NOT NULL,
    anh_huong        text,
    muc_do           text NOT NULL,
    -- Ngữ cảnh tự thu ở trình duyệt (không bắt gõ): màn đang mở, trình duyệt, cỡ màn.
    man_hinh         text,
    trinh_duyet      text,
    co_man           text,
    -- Số tệp người gửi ĐÃ CHỌN lúc bấm Gửi. So với số dòng tệp thật để biết lượt
    -- tải nào đứt giữa chừng ("2/3 tệp đã lên").
    so_tep_chon      smallint NOT NULL DEFAULT 0,
    CONSTRAINT phieu_bao_loi_id_clinic_key UNIQUE (id, clinic_id),
    CONSTRAINT phieu_bao_loi_ho_ten_co CHECK (
        btrim(ho_ten) <> '' AND length(ho_ten) <= 200),
    CONSTRAINT phieu_bao_loi_vai_tro_co CHECK (
        btrim(vai_tro) <> '' AND length(vai_tro) <= 100),
    CONSTRAINT phieu_bao_loi_kho_o_buoc_co CHECK (
        btrim(kho_o_buoc) <> '' AND length(kho_o_buoc) <= 4000),
    CONSTRAINT phieu_bao_loi_chu_vua CHECK (
        coalesce(length(dang_lam), 0) <= 4000
        AND coalesce(length(anh_huong), 0) <= 4000
        AND coalesce(length(man_hinh), 0) <= 2000
        AND coalesce(length(trinh_duyet), 0) <= 1000
        AND coalesce(length(co_man), 0) <= 40),
    CONSTRAINT phieu_bao_loi_muc_do_biet CHECK (
        muc_do IN ('khong_lam_tiep', 'mat_thoi_gian', 'gop_y')),
    CONSTRAINT phieu_bao_loi_so_tep_chon CHECK (so_tep_chon BETWEEN 0 AND 20)
);
CREATE INDEX IF NOT EXISTS ix_phieu_bao_loi_clinic_gui
    ON public.phieu_bao_loi (clinic_id, gui_luc DESC);

COMMENT ON TABLE public.phieu_bao_loi IS
'Phiếu báo lỗi của nhân viên (nút nổi mọi màn, 03/12/2026). Xem ở /ops?tab=bao-loi.';
COMMENT ON COLUMN public.phieu_bao_loi.muc_do IS
'khong_lam_tiep = không làm tiếp được · mat_thoi_gian = làm được nhưng mất thời gian · gop_y = góp ý';

-- ── 2. Sổ xử lý (chỉ thêm) ───────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS public.phieu_bao_loi_xu_ly (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    clinic_id    uuid NOT NULL,
    phieu_id     uuid NOT NULL,
    trang_thai   text NOT NULL,
    ghi_chu      text,
    boi_staff_id uuid NOT NULL REFERENCES public.staff (id) ON DELETE RESTRICT,
    luc          timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT phieu_bao_loi_xu_ly_phieu_fkey
        FOREIGN KEY (phieu_id, clinic_id)
        REFERENCES public.phieu_bao_loi (id, clinic_id) ON DELETE RESTRICT,
    CONSTRAINT phieu_bao_loi_xu_ly_trang_thai_biet CHECK (
        trang_thai IN ('moi', 'dang_sua', 'da_sua', 'bo_qua')),
    CONSTRAINT phieu_bao_loi_xu_ly_ghi_chu_vua CHECK (
        coalesce(length(ghi_chu), 0) <= 2000)
);
CREATE INDEX IF NOT EXISTS ix_phieu_bao_loi_xu_ly_phieu
    ON public.phieu_bao_loi_xu_ly (phieu_id, luc DESC, id DESC);

COMMENT ON TABLE public.phieu_bao_loi_xu_ly IS
'Sổ xử lý phiếu báo lỗi — chỉ thêm. Trạng thái hiện tại = dòng mới nhất; không có dòng = moi.';
COMMENT ON COLUMN public.phieu_bao_loi_xu_ly.trang_thai IS
'moi = chưa xem · dang_sua = đang sửa · da_sua = đã sửa · bo_qua = không phải lỗi / không sửa';

-- ── 3. Tệp kèm phiếu ─────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS public.phieu_bao_loi_tep (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    clinic_id            uuid NOT NULL REFERENCES public.clinic (id) ON DELETE RESTRICT,
    phieu_id             uuid NOT NULL,
    khoa                 text NOT NULL UNIQUE,
    mime                 text NOT NULL,
    loai                 text NOT NULL,
    ten_goc              text,
    so_byte              bigint NOT NULL CHECK (so_byte > 0),
    sha256               text NOT NULL,
    tai_len_boi_staff_id uuid NOT NULL REFERENCES public.staff (id) ON DELETE RESTRICT,
    tai_len_luc          timestamptz NOT NULL DEFAULT now(),
    -- Cùng cột đẩy tệp với tep_ket_qua / anh_chuyen_khoan — day_tep đọc chung.
    vi_tri               text NOT NULL DEFAULT 'vps',
    da_day_luc           timestamptz,
    so_lan_day_loi       int NOT NULL DEFAULT 0,
    loi_day_cuoi         text,
    day_loi_luc          timestamptz,
    da_xoa_ban_vps_luc   timestamptz,
    -- Luôn NULL (không có job dọn) — để câu chọn lô của day_tep dùng chung.
    da_don_tep_luc       timestamptz,
    CONSTRAINT phieu_bao_loi_tep_phieu_fkey
        FOREIGN KEY (phieu_id, clinic_id)
        REFERENCES public.phieu_bao_loi (id, clinic_id) ON DELETE RESTRICT,
    CONSTRAINT phieu_bao_loi_tep_loai_biet CHECK (loai IN ('ANH', 'VIDEO')),
    CONSTRAINT phieu_bao_loi_tep_ten_vua CHECK (coalesce(length(ten_goc), 0) <= 255),
    CONSTRAINT phieu_bao_loi_tep_vi_tri_hop_le CHECK (
        vi_tri IN ('vps', 'cfs')
        AND so_lan_day_loi >= 0
        AND (vi_tri = 'cfs' OR (da_day_luc IS NULL AND da_xoa_ban_vps_luc IS NULL))
        AND (da_xoa_ban_vps_luc IS NULL OR da_day_luc IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS ix_phieu_bao_loi_tep_phieu
    ON public.phieu_bao_loi_tep (phieu_id);
CREATE INDEX IF NOT EXISTS idx_phieu_bao_loi_tep_cho_day
    ON public.phieu_bao_loi_tep (tai_len_luc) WHERE vi_tri = 'vps';

COMMENT ON TABLE public.phieu_bao_loi_tep IS
'Ảnh/video kèm phiếu báo lỗi. Ổ VPS trước → day-tep đẩy sang CFS. Tối đa 20 tệp một phiếu (trigger).';

-- Trần 20 tệp một phiếu. Khoá dòng phiếu rồi mới đếm: hai lượt tải song song
-- của cùng phiếu xếp hàng ở đây, lượt thứ 21 luôn thua — dù Python có kiểm
-- trước hay không.
CREATE OR REPLACE FUNCTION public.phieu_bao_loi_tep_tran()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
    so integer;
BEGIN
    PERFORM 1 FROM public.phieu_bao_loi
     WHERE id = NEW.phieu_id AND clinic_id = NEW.clinic_id
       FOR UPDATE;
    SELECT count(*) INTO so FROM public.phieu_bao_loi_tep
     WHERE phieu_id = NEW.phieu_id;
    IF so >= 20 THEN
        RAISE EXCEPTION 'phiếu báo lỗi đã đủ 20 tệp'
            USING ERRCODE = 'check_violation',
                  CONSTRAINT = 'phieu_bao_loi_tep_toi_da_20';
    END IF;
    RETURN NEW;
END
$$;
REVOKE ALL ON FUNCTION public.phieu_bao_loi_tep_tran() FROM PUBLIC;

DROP TRIGGER IF EXISTS trg_phieu_bao_loi_tep_tran ON public.phieu_bao_loi_tep;
CREATE TRIGGER trg_phieu_bao_loi_tep_tran
    BEFORE INSERT ON public.phieu_bao_loi_tep
    FOR EACH ROW EXECUTE FUNCTION public.phieu_bao_loi_tep_tran();

-- ── 4. Quyền: chỉ API ────────────────────────────────────────────────────────
ALTER TABLE public.phieu_bao_loi ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.phieu_bao_loi_xu_ly ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.phieu_bao_loi_tep ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.phieu_bao_loi, public.phieu_bao_loi_xu_ly,
    public.phieu_bao_loi_tep FROM anon, authenticated;
GRANT SELECT, INSERT ON public.phieu_bao_loi TO service_role;
GRANT SELECT, INSERT ON public.phieu_bao_loi_xu_ly TO service_role;
-- UPDATE cho cột đẩy tệp (day_tep).
GRANT SELECT, INSERT, UPDATE ON public.phieu_bao_loi_tep TO service_role;

-- ── 5. Báo tin cho màn (SSE) ─────────────────────────────────────────────────
-- Chỉ khi THÊM: việc đẩy tệp (UPDATE vi_tri…) không làm màn tải lại.
DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['phieu_bao_loi', 'phieu_bao_loi_xu_ly', 'phieu_bao_loi_tep']
    LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS %I ON public.%I', 'trg_notify_' || t, t);
        EXECUTE format(
            'CREATE TRIGGER %I AFTER INSERT ON public.%I '
            'FOR EACH ROW EXECUTE FUNCTION public.notify_row_change()',
            'trg_notify_' || t, t
        );
    END LOOP;
END $$;
