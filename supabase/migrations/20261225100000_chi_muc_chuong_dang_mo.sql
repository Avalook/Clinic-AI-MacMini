-- Chỉ mục cho chuông (`src/clinicai/services/chuong_sql.py`): "50 thông báo khẩn /
-- mới nhất còn mở của vai tôi, và đích danh tôi".
--
-- Đo trên prod 25/12/2026: câu chuông tốn thời gian nhất cả database (284 nghìn
-- lượt, trung bình 0,67 giây) vì đọc MỌI thông báo còn mở (33 nghìn / 146 nghìn hàng)
-- rồi mới lấy 50. `idx_thong_bao_cho_toi` không xếp theo KHẨN trước nên không dừng sớm.
--
-- Biểu thức và vị từ trùng từng chữ với câu truy vấn. Dựng thường (không
-- CONCURRENTLY: sổ migration chạy trong giao dịch) — khoá ghi bảng dưới một giây.
-- Idempotent.

CREATE INDEX IF NOT EXISTS ix_thong_bao_mo_theo_vai
    ON public.thong_bao (clinic_id, vai_nhan, ((muc_do = 'KHAN')) DESC, tao_luc DESC)
    WHERE da_xu_ly_luc IS NULL;

CREATE INDEX IF NOT EXISTS ix_thong_bao_mo_theo_nguoi
    ON public.thong_bao (clinic_id, nguoi_nhan_staff_id,
                         ((muc_do = 'KHAN')) DESC, tao_luc DESC)
    WHERE da_xu_ly_luc IS NULL AND nguoi_nhan_staff_id IS NOT NULL;
