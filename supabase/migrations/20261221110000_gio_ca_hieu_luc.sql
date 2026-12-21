-- Tài chính chặng 1c (kế hoạch docs/KE-HOACH-TAI-CHINH.md mục 4.2): giờ ca theo ngày.
--
-- Vì sao: giờ ca nằm ở clinic.settings->'ca_lam_viec' và bị GHI ĐÈ khi quản lý sửa
-- (router config.sua_ca_lam_viec). Báo cáo cuối ca, chốt ca, kiểm kê ca, danh sách
-- hoá đơn lọc ca của NGÀY CŨ vì vậy cắt theo giờ MỚI — tiền nhảy ca sau khi sửa.
-- Từ nay mỗi lần sửa để lại một dòng "từ ngày D dùng giờ này"; đọc ngày D lấy dòng
-- có tu_ngay lớn nhất ≤ D (services/gio_ca_theo_ngay.py).
--
-- KHÔNG nạp sẵn dòng nào: chưa có dòng thì đọc clinic.settings như trước đây (đúng
-- từng chữ hành vi cũ). Lần sửa ĐẦU TIÊN ghi mốc gốc 2000-01-01 = giờ cũ ngay trước
-- khi sửa, rồi dòng hôm nay = giờ mới (gio_ca_theo_ngay.luu_gio_ca).
-- Sửa nhiều lần trong một ngày: dòng hôm nay được thay (hiệu lực từ hôm nay, như
-- trước đây). Dòng của ngày đã qua không sửa / xoá được.
--
-- Chạy lại được.

CREATE TABLE IF NOT EXISTS public.gio_ca_hieu_luc (
    clinic_id    uuid NOT NULL REFERENCES public.clinic (id) ON DELETE RESTRICT,
    tu_ngay      date NOT NULL,
    -- Cùng dạng clinic.settings->'ca_lam_viec'; NULL = chưa cài (giờ mặc định).
    ca_lam_viec  jsonb,
    luc          timestamptz NOT NULL DEFAULT now(),
    boi          uuid,
    PRIMARY KEY (clinic_id, tu_ngay)
);

COMMENT ON TABLE public.gio_ca_hieu_luc IS
'Giờ ca theo ngày hiệu lực (tài chính 1c, 21/12/2026). Giờ ca của ngày D = dòng có tu_ngay lớn nhất ≤ D; không có dòng thì clinic.settings. Ngày đã qua không sửa được.';

-- ── Không sửa quá khứ ─────────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION public.gio_ca_hieu_luc_khong_sua_qua_khu()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.tu_ngay < (now() AT TIME ZONE 'Asia/Ho_Chi_Minh')::date THEN
        RAISE EXCEPTION 'Giờ ca của ngày đã qua (%) không sửa được — sửa thì có hiệu lực từ hôm nay', OLD.tu_ngay
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;

DROP TRIGGER IF EXISTS trg_gio_ca_hieu_luc_khong_sua_qua_khu ON public.gio_ca_hieu_luc;
CREATE TRIGGER trg_gio_ca_hieu_luc_khong_sua_qua_khu
    BEFORE UPDATE OR DELETE ON public.gio_ca_hieu_luc
    FOR EACH ROW EXECUTE FUNCTION public.gio_ca_hieu_luc_khong_sua_qua_khu();

ALTER TABLE public.gio_ca_hieu_luc ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS gio_ca_hieu_luc_select_own_clinic ON public.gio_ca_hieu_luc;
CREATE POLICY gio_ca_hieu_luc_select_own_clinic ON public.gio_ca_hieu_luc
    FOR SELECT TO authenticated USING (clinic_id IN (SELECT current_clinic_ids()));
GRANT SELECT ON public.gio_ca_hieu_luc TO authenticated;
GRANT SELECT, INSERT, UPDATE ON public.gio_ca_hieu_luc TO service_role;
