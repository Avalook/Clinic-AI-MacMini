-- Chỉ mục cho "Luật 2" của câu giành sự kiện (`src/clinicai/events/worker.py`,
-- `_NHAN_MOT_DONG`): "còn sự kiện cũ hơn của cùng đối tượng chưa xong thì chờ".
--
-- Điều kiện đó lọc `status <> 'DONE'`, KHÔNG khớp chỉ mục một phần nào đang có
-- (`ix_event_delivery_theo_aggregate` chỉ phủ PENDING/RETRY), nên Postgres quét
-- cả bảng `event_delivery` (434k dòng, 13/12/2026) cho MỖI ứng viên. Khi nhiều sự
-- kiện của cùng một lượt khám xếp hàng, ứng viên bị chặn nối nhau → mỗi lần giành
-- mất ~3 giây → worker xả không kịp → hàng dồn → bàn tư vấn/bàn khám không thấy
-- khách mới (sự cố 13/12/2026 14:45, đo bằng pg_stat_statements trên prod).
--
-- Vị từ chỉ mục trùng từng chữ với vị từ trong câu (`status <> 'DONE'`) để bộ lập
-- kế hoạch chứng minh được. Dòng chưa xong chỉ vài trăm → chỉ mục rất nhỏ.
-- Dựng thường (không CONCURRENTLY: không chạy được trong giao dịch của sổ
-- migration) — khoá ghi bảng trong lúc quét một lượt (~100 MB). Idempotent.

CREATE INDEX IF NOT EXISTS ix_event_delivery_chua_xong
    ON public.event_delivery (consumer, aggregate_id, aggregate_version)
    WHERE status <> 'DONE';
