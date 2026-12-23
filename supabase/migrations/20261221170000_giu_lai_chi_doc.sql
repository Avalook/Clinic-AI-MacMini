-- Tài chính chặng 3d (Tuyền chốt 21/12/2026): bỏ "giữ lại tiền thừa".
--
-- Tiền thừa (dịch vụ đã trả mà bỏ / không làm) tự nằm trong VÍ khách — sổ nghĩa vụ
-- tính ra, không cần ai bấm "Giữ lại". Check-out không chặn vì tiền thừa nữa.
-- Bảng `tien_thua_giu_lai` chỉ còn là LỊCH SỬ (báo cáo cũ đọc), không ai ghi thêm:
-- cửa API và lệnh ghi đã xoá; Postgres cấm ghi để không đường nào sống lại lặng lẽ.

CREATE OR REPLACE FUNCTION public.tien_thua_giu_lai_chi_doc()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'tien_thua_giu_lai: đã bỏ "giữ lại" (21/12/2026) — tiền thừa tự vào ví khách'
        USING ERRCODE = 'insufficient_privilege';
END $$;

DROP TRIGGER IF EXISTS trg_tien_thua_giu_lai_chi_doc ON public.tien_thua_giu_lai;
CREATE TRIGGER trg_tien_thua_giu_lai_chi_doc
    BEFORE INSERT OR UPDATE OR DELETE ON public.tien_thua_giu_lai
    FOR EACH ROW EXECUTE FUNCTION public.tien_thua_giu_lai_chi_doc();

DROP TRIGGER IF EXISTS trg_tien_thua_giu_lai_khong_truncate ON public.tien_thua_giu_lai;
CREATE TRIGGER trg_tien_thua_giu_lai_khong_truncate
    BEFORE TRUNCATE ON public.tien_thua_giu_lai
    FOR EACH STATEMENT EXECUTE FUNCTION public.tien_thua_giu_lai_chi_doc();
