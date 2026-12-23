-- BÁO TIN CHO MÀN khi hẹn / bỏ hẹn làm dịch vụ đợt sau (22/12/2026, tài chính chặng 6).
--
-- Khu "Dịch vụ đã về còn chờ" (tab Việc còn tồn) nghe bảng này qua SSE: quầy khác
-- hẹn hay bỏ hẹn thì danh sách tự mới. Mẫu trigger: 20260806000001.
-- Chạy lại được.

DROP TRIGGER IF EXISTS trg_notify_hen_lam_dot_sau ON public.hen_lam_dot_sau;
CREATE TRIGGER trg_notify_hen_lam_dot_sau
    AFTER INSERT OR UPDATE ON public.hen_lam_dot_sau
    FOR EACH ROW EXECUTE FUNCTION public.notify_row_change();
