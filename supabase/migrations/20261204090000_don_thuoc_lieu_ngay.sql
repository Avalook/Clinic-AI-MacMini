-- Đơn thuốc theo liều × số ngày (Tuyền 03/12/2026, docs/KE-HOACH-DON-THUOC-LIEU-NGAY.md
-- việc 2). Bác sĩ khai LIỀU 1 NGÀY (số thuốc uống trong 1 ngày, theo đơn vị liều của
-- thuốc) và SỐ NGÀY; máy chủ tính số lượng = liều × số ngày (làm tròn lên) lúc lưu và
-- ghi vào `quantity` như cũ — quầy, bản in, báo cáo vẫn đọc `quantity`/`unit`.
--
-- Hai cột là SỰ VIỆC bác sĩ khai (luật thiết kế 3), cả hai NULL được: để trống = như
-- trước (thuốc bôi / gel / xịt, đơn cũ — số lượng nhập tay). Chỉ thêm cột, KHÔNG sửa
-- dòng cũ. Trần trên (100 / 365) ép ở máy chủ, có câu tiếng Việt; ở đây chỉ chặn số
-- vô nghĩa (≤ 0) để một lối ghi khác không lọt.

ALTER TABLE public.prescription
    ADD COLUMN IF NOT EXISTS lieu_ngay numeric(10, 3),
    ADD COLUMN IF NOT EXISTS so_ngay integer;

ALTER TABLE public.prescription
    DROP CONSTRAINT IF EXISTS prescription_lieu_ngay_duong,
    ADD CONSTRAINT prescription_lieu_ngay_duong CHECK (lieu_ngay IS NULL OR lieu_ngay > 0),
    DROP CONSTRAINT IF EXISTS prescription_so_ngay_duong,
    ADD CONSTRAINT prescription_so_ngay_duong CHECK (so_ngay IS NULL OR so_ngay > 0);

COMMENT ON COLUMN public.prescription.lieu_ngay IS
    'Liều 1 ngày bác sĩ khai (đơn vị liều của thuốc). NULL = không khai, số lượng nhập tay.';
COMMENT ON COLUMN public.prescription.so_ngay IS
    'Số ngày dùng bác sĩ khai. Có cả liều thì quantity = liều × số ngày (máy chủ tính).';

NOTIFY pgrst, 'reload schema';
