-- Kiểm kê gộp (Tuyền 08/12/2026, docs/KE-HOACH-KIEM-KE-GOP.md): bỏ kiểm đầu ca /
-- cuối ca, chỉ còn "lần kiểm kê" (loai KIEM_KE), kiểm lúc nào cũng được, nhiều lần
-- một ngày. Phiếu DAU / CUOI / DOT_XUAT cũ giữ nguyên (ngày cũ tính như cũ).
--
-- * Mỗi cơ sở chỉ MỘT lần kiểm đang nháp: hai người bấm "Kiểm kê" cùng lúc nhận
--   lại cùng một phiếu (UNIQUE từng phần, ép ở Postgres).
-- * `chep_tu_id`: lần này đã chép số từ lần nào (nút "Chép số lần kiểm gần nhất").
-- * `chi_ghi_so`: bản sửa của một lần cũ đã có lần kiểm sau chặn hoàn tác — chỉ
--   ghi lại số đúng, KHÔNG sửa tồn (Q2). Phiếu này không bao giờ điều chỉnh tồn,
--   và mọi bản sửa nối sau nó cũng chỉ ghi số.
--
-- Diễn tập: chạy lại migration không đổi dữ liệu, không lỗi.
-- Rollback ứng dụng: giữ cột / phiếu KIEM_KE; bản cũ không đọc loai KIEM_KE thì
-- báo cáo hàng hoá chỉ thiếu cột kiểm của ngày mới — không DROP gì.

ALTER TABLE public.kiem_ke_ca DROP CONSTRAINT IF EXISTS kiem_ke_ca_loai_check;
ALTER TABLE public.kiem_ke_ca
    ADD CONSTRAINT kiem_ke_ca_loai_check
    CHECK (loai IN ('DAU', 'CUOI', 'DOT_XUAT', 'KIEM_KE'));

ALTER TABLE public.kiem_ke_ca
    ADD COLUMN IF NOT EXISTS chep_tu_id uuid
        REFERENCES public.kiem_ke_ca(id) ON DELETE RESTRICT,
    ADD COLUMN IF NOT EXISTS chi_ghi_so boolean NOT NULL DEFAULT false;

ALTER TABLE public.kiem_ke_ca DROP CONSTRAINT IF EXISTS kiem_ke_ca_chi_ghi_so_la_ban_sua;
ALTER TABLE public.kiem_ke_ca
    ADD CONSTRAINT kiem_ke_ca_chi_ghi_so_la_ban_sua CHECK (
        NOT chi_ghi_so OR (phieu_truoc_id IS NOT NULL AND dieu_chinh_luc IS NULL));

CREATE UNIQUE INDEX IF NOT EXISTS uq_kiem_ke_mot_nhap
    ON public.kiem_ke_ca (location_id)
    WHERE loai = 'KIEM_KE' AND trang_thai = 'NHAP' AND phieu_truoc_id IS NULL;

CREATE OR REPLACE FUNCTION public.kiem_ke_ca_phien_ban_hop_le()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p public.kiem_ke_ca;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF (NEW.phieu_truoc_id, NEW.phien_ban, NEW.ly_do_sua, NEW.chi_ghi_so)
            IS DISTINCT FROM (OLD.phieu_truoc_id, OLD.phien_ban, OLD.ly_do_sua,
                              OLD.chi_ghi_so) THEN
            RAISE EXCEPTION 'Không sửa liên kết hoặc lý do phiên bản kiểm kê'
                USING ERRCODE = '23514';
        END IF;
        IF OLD.trang_thai = 'CHOT' AND NEW.moc_ton_luc IS DISTINCT FROM OLD.moc_ton_luc THEN
            RAISE EXCEPTION 'Không sửa mốc tồn của phiếu đã chốt' USING ERRCODE = '23514';
        END IF;
        IF OLD.dieu_chinh_luc IS NULL AND NEW.dieu_chinh_luc IS NOT NULL
           AND EXISTS (SELECT 1 FROM public.kiem_ke_ca WHERE phieu_truoc_id = NEW.id) THEN
            RAISE EXCEPTION 'Phiếu đã có bản sửa, không điều chỉnh bản cũ'
                USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.phieu_truoc_id IS NULL THEN
        IF NEW.chi_ghi_so THEN
            RAISE EXCEPTION 'Chỉ bản sửa mới được đánh dấu chỉ ghi số'
                USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    SELECT * INTO p FROM public.kiem_ke_ca WHERE id = NEW.phieu_truoc_id FOR UPDATE;
    IF p.id IS NULL OR p.trang_thai <> 'CHOT'
       OR (NEW.clinic_id, NEW.location_id, NEW.ngay, NEW.ca, NEW.loai, NEW.phien_ban)
            IS DISTINCT FROM (p.clinic_id, p.location_id, p.ngay, p.ca, p.loai, p.phien_ban + 1) THEN
        RAISE EXCEPTION 'Phiên bản sửa phải nối phiếu đã chốt cùng ca'
            USING ERRCODE = '23514';
    END IF;
    -- Gốc còn điều chỉnh tồn (chưa hoàn tác) thì bản sửa không được sửa tồn lần
    -- hai: chỉ được là bản "chỉ ghi số". Gốc đã chỉ ghi số thì nối tiếp cũng vậy.
    IF ((p.dieu_chinh_luc IS NOT NULL AND p.hoan_tac_luc IS NULL) OR p.chi_ghi_so)
       AND NOT NEW.chi_ghi_so THEN
        RAISE EXCEPTION 'Bản sửa của phiếu còn điều chỉnh tồn phải hoàn tác trước hoặc chỉ ghi số'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$;
DROP TRIGGER IF EXISTS kiem_ke_ca_phien_ban_hop_le ON public.kiem_ke_ca;
CREATE TRIGGER kiem_ke_ca_phien_ban_hop_le BEFORE INSERT OR UPDATE ON public.kiem_ke_ca
    FOR EACH ROW EXECUTE FUNCTION public.kiem_ke_ca_phien_ban_hop_le();
NOTIFY pgrst, 'reload schema';
