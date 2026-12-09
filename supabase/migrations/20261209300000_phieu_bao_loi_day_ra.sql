-- ĐẨY PHIẾU BÁO LỖI RA NOTION + TELEGRAM (Tuyền 09/12/2026).
--
-- Hệ thống là GỐC; Notion chỉ là bản chép để xem, Telegram chỉ là tiếng chuông.
-- Bảng này là sổ "đã đẩy tới đâu" của từng phiếu — tách khỏi `phieu_bao_loi`
-- để phiếu (dữ liệu nghiệp vụ, chỉ thêm) không bị UPDATE vì chuyện đồng bộ.
--
-- Vòng đẩy chạy mỗi phút trong worker su-kien (services/bao_loi_day_ra.py):
--   * chưa có dòng ở đây          = phiếu mới → báo Telegram + tạo trang Notion;
--   * notion_page_id rỗng         = chưa tạo được trang (lỗi lần trước) → thử lại;
--   * notion_dau khác dấu hiện tại = trạng thái / ghi chú / số tệp đã đổi → cập nhật.
-- Notion / Telegram sập thì dòng giữ nguyên, vòng sau đẩy lại — không mất phiếu.

CREATE TABLE IF NOT EXISTS public.phieu_bao_loi_day_ra (
    phieu_id        uuid PRIMARY KEY,
    clinic_id       uuid NOT NULL REFERENCES public.clinic (id) ON DELETE RESTRICT,
    telegram_luc    timestamptz,
    notion_page_id  text,
    -- Dấu của nội dung đã đẩy lên Notion lần cuối (id dòng xử lý mới nhất + số
    -- tệp). Khác dấu hiện tại → cần cập nhật trang.
    notion_dau      text,
    notion_luc      timestamptz,
    -- Lỗi lần gửi gần nhất của từng kênh (đã che khoá); gửi được thì xoá.
    telegram_loi    text,
    notion_loi      text,
    CONSTRAINT phieu_bao_loi_day_ra_phieu_fkey
        FOREIGN KEY (phieu_id, clinic_id)
        REFERENCES public.phieu_bao_loi (id, clinic_id) ON DELETE RESTRICT,
    CONSTRAINT phieu_bao_loi_day_ra_loi_vua CHECK (
        coalesce(length(telegram_loi), 0) <= 500
        AND coalesce(length(notion_loi), 0) <= 500)
);
CREATE INDEX IF NOT EXISTS ix_phieu_bao_loi_day_ra_clinic
    ON public.phieu_bao_loi_day_ra (clinic_id, phieu_id);

COMMENT ON TABLE public.phieu_bao_loi_day_ra IS
'Sổ đồng bộ phiếu báo lỗi ra Notion + Telegram (09/12/2026). Gốc vẫn là phieu_bao_loi.';

-- Phiếu đã có từ trước: KHÔNG dội Telegram hàng loạt (chỉ báo phiếu mới), nhưng
-- vẫn chép lên Notion (notion_page_id rỗng → vòng đẩy tạo trang).
INSERT INTO public.phieu_bao_loi_day_ra (phieu_id, clinic_id, telegram_luc)
SELECT id, clinic_id, now() FROM public.phieu_bao_loi
ON CONFLICT (phieu_id) DO NOTHING;

ALTER TABLE public.phieu_bao_loi_day_ra ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.phieu_bao_loi_day_ra FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.phieu_bao_loi_day_ra TO service_role;
