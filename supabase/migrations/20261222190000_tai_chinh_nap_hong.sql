-- Lượt cũ nạp số đầu kỳ bị hỏng (lỗi T5).
--
-- Trước đây lượt hỏng chỉ có một dòng log rồi sổ vẫn được đánh dấu nạp xong: khoản nợ
-- cũ của lượt ấy biến mất khỏi sổ. Giờ ghi lại {mã lượt: số lần đã thử}; worker nạp
-- lại, còn sót thì báo cáo nói ra (services/tai_chinh/dau_ky.py).
ALTER TABLE public.tai_chinh_moc
    ADD COLUMN IF NOT EXISTS nap_hong jsonb NOT NULL DEFAULT '{}'::jsonb;

COMMENT ON COLUMN public.tai_chinh_moc.nap_hong IS
    'Lượt nạp đầu kỳ còn hỏng: {visit_id: số lần đã thử}. Rỗng = nạp đủ.';

NOTIFY pgrst, 'reload schema';
