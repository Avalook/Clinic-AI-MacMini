-- Số dư ĐẦU KỲ của sổ doanh thu và sổ nghĩa vụ (kế hoạch tài chính M4).
--
-- Trước đây dòng DAU_KY chỉ được ghi khi một việc chạm vào lượt cũ: khách nợ / tiền
-- thừa / tiền nhận trước của lượt không ai chạm thì không có mặt trong sổ nào.
-- Worker nạp MỘT lần mọi lượt có trước mốc (services/tai_chinh/dau_ky.py); con trỏ
-- (nap_den, nap_den_id) nhớ chỗ dừng.
--
-- ``nap_bat_dau``: lúc code mới bắt đầu nạp. ``bat_dau`` dời về đúng lúc ấy, để
-- lượt mở giữa lúc áp migration và lúc deploy vẫn được nạp.
ALTER TABLE public.tai_chinh_moc
    ADD COLUMN IF NOT EXISTS nap_bat_dau timestamptz,
    ADD COLUMN IF NOT EXISTS nap_den     timestamptz,
    ADD COLUMN IF NOT EXISTS nap_den_id  uuid,
    ADD COLUMN IF NOT EXISTS nap_xong    boolean NOT NULL DEFAULT false;

GRANT SELECT, UPDATE ON public.tai_chinh_moc TO service_role;
