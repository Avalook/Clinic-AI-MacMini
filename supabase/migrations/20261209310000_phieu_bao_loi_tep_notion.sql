-- ẢNH/VIDEO PHIẾU BÁO LỖI LÊN Ô "Hình ảnh / video ghi lại lỗi" TRÊN NOTION
-- (Tuyền 09/12/2026: "ảnh và video về ô luôn trong trang notion, không cần link").
--
-- Sổ "tệp nào đã tải lên Notion" — tách khỏi `phieu_bao_loi_tep` (sự việc tải
-- tệp, không UPDATE vì chuyện đồng bộ). Vòng chạy trong worker day-tep (container
-- duy nhất gắn ổ chứa tệp), services/bao_loi_tep_notion.py:
--   * chưa có dòng / upload_id rỗng        = chưa tải → tải lên Notion;
--   * gan_luc rỗng                          = tải rồi chưa gắn vào trang → gắn;
--   * tải quá 50 phút mà chưa gắn           = Notion đã cho hết hạn (1 giờ) → tải lại.
-- Notion cho dùng lại upload_id mãi sau lần gắn đầu (docs "File lifecycle and reuse").

CREATE TABLE IF NOT EXISTS public.phieu_bao_loi_tep_notion (
    tep_id     uuid PRIMARY KEY REFERENCES public.phieu_bao_loi_tep (id) ON DELETE RESTRICT,
    clinic_id  uuid NOT NULL REFERENCES public.clinic (id) ON DELETE RESTRICT,
    upload_id  text,
    tai_luc    timestamptz,
    gan_luc    timestamptz,
    -- Lỗi lần gần nhất (đã che khoá); làm được thì xoá.
    loi        text,
    -- Lỗi của RIÊNG tệp này (mất khỏi ổ, Notion từ chối tệp…): chờ 30 phút mới
    -- thử lại, để một tệp hỏng không bị gửi lại mỗi 30s. Lỗi cả kênh: NULL.
    loi_luc    timestamptz,
    CONSTRAINT phieu_bao_loi_tep_notion_loi_vua CHECK (coalesce(length(loi), 0) <= 500),
    CONSTRAINT phieu_bao_loi_tep_notion_gan_sau_tai CHECK (gan_luc IS NULL OR upload_id IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS ix_phieu_bao_loi_tep_notion_clinic
    ON public.phieu_bao_loi_tep_notion (clinic_id, tep_id);

COMMENT ON TABLE public.phieu_bao_loi_tep_notion IS
'Sổ tải ảnh/video phiếu báo lỗi lên Notion (09/12/2026). Gốc vẫn là phieu_bao_loi_tep.';

ALTER TABLE public.phieu_bao_loi_tep_notion ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.phieu_bao_loi_tep_notion FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE ON public.phieu_bao_loi_tep_notion TO service_role;
