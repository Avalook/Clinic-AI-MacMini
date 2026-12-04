-- Phiếu báo lỗi — bổ sung sau soát + CI (03/12/2026).
--
-- 1. Quyền KHOÁ DÒNG cho service_role. Trigger trần 20 tệp
--    (`phieu_bao_loi_tep_tran`) và lệnh đổi trạng thái (`BaoLoiService.ghi_xu_ly`)
--    đều `SELECT … FOR UPDATE` dòng `phieu_bao_loi` để hai lượt chen nhau xếp hàng.
--    Postgres đòi quyền UPDATE trên ít nhất một cột cho mọi kiểu khoá dòng;
--    migration 20261203400000 chỉ cấp SELECT, INSERT → nếu API nối DB bằng
--    service_role thì gắn tệp / đổi trạng thái "permission denied". Cấp UPDATE
--    đúng cột `id` (khoá chính, khoá ngoại RESTRICT trỏ vào): đủ để khoá dòng, không
--    mở đường sửa nội dung phiếu — phiếu vẫn chỉ thêm (luật 4).
GRANT UPDATE (id) ON public.phieu_bao_loi TO service_role;

-- 2. Sổ xử lý có `clinic_id` thì phải có khoá ngoại thẳng tới `clinic`
--    (supabase/tests/multi_tenant_foundation.sql canh mọi bảng). Khoá ngoại ghép
--    (phieu_id, clinic_id) → phiếu đã đúng phòng khám, đây là luật chung của nền.
--    Bỏ-rồi-thêm để chạy lại được (CI áp mọi migration hai lần).
ALTER TABLE public.phieu_bao_loi_xu_ly
    DROP CONSTRAINT IF EXISTS phieu_bao_loi_xu_ly_clinic_fkey;
ALTER TABLE public.phieu_bao_loi_xu_ly
    ADD CONSTRAINT phieu_bao_loi_xu_ly_clinic_fkey
    FOREIGN KEY (clinic_id) REFERENCES public.clinic (id) ON DELETE RESTRICT;

-- 3. Mọi lần đọc lọc theo clinic_id → clinic_id đứng ĐẦU một chỉ mục (luật nền,
--    multi_tenant_foundation.sql). Sổ xử lý: thay hẳn chỉ mục cũ. Bảng tệp: giữ
--    chỉ mục (phieu_id) cũ vì trigger trần 20 tệp đếm theo phieu_id.
DROP INDEX IF EXISTS public.ix_phieu_bao_loi_xu_ly_phieu;
CREATE INDEX IF NOT EXISTS ix_phieu_bao_loi_xu_ly_clinic_phieu
    ON public.phieu_bao_loi_xu_ly (clinic_id, phieu_id, luc DESC, id DESC);
CREATE INDEX IF NOT EXISTS ix_phieu_bao_loi_tep_clinic_phieu
    ON public.phieu_bao_loi_tep (clinic_id, phieu_id);
