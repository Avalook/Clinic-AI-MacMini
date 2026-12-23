-- Tiền lẻ đầu ca (mẫu "Thống kê cuối ngày" của phòng khám, ô C16): mỗi thu ngân được
-- cấp một khoản tiền lẻ đầu ca để thối lại. Khoản này KHÔNG phải tiền thu của khách:
-- không vào thực thu, doanh thu hay sổ nào; chỉ để đếm ngăn kéo cuối ca
-- (tiền mặt phải có = tiền lẻ đầu ca + thực thu tiền mặt của người ấy trong ca).
--
-- Khác tính năng "Tiền mặt két" đã tắt 03/12 (bảng ket_tien_mat_ca): không đếm két,
-- không chốt két. Không bắt buộc ghi — không ghi thì mọi thứ chạy như cũ.
--
-- Chỉ thêm. Sửa = ghi dòng mới; bỏ = dòng mới có so_tien NULL. Dòng id lớn nhất của
-- (người, ngày, ca, quầy) là dòng đang dùng. Chạy lại được.

CREATE TABLE IF NOT EXISTS public.tien_le_dau_ca (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    clinic_id    uuid NOT NULL REFERENCES public.clinic (id) ON DELETE RESTRICT,
    location_id  uuid NOT NULL REFERENCES public.clinic_location (id) ON DELETE RESTRICT,
    nguoi        uuid NOT NULL REFERENCES public.staff (id) ON DELETE RESTRICT,
    ngay         date NOT NULL,
    ca           text NOT NULL CHECK (ca IN ('SANG', 'CHIEU', 'TOI')),
    quay         text NOT NULL CHECK (quay IN ('dich_vu', 'thuoc')),
    so_tien      numeric(12, 0) CHECK (so_tien >= 0),
    ghi_chu      text CHECK (length(ghi_chu) <= 300),
    luc          timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_tien_le_dau_ca_ngay
    ON public.tien_le_dau_ca (clinic_id, ngay, quay, nguoi, ca, id DESC);

COMMENT ON TABLE public.tien_le_dau_ca IS
'Tiền lẻ cấp đầu ca cho từng thu ngân (22/12/2026). Chỉ thêm; so_tien NULL = bỏ khoản đã ghi. Không phải tiền thu, không vào sổ nào.';

CREATE OR REPLACE FUNCTION public.tien_le_dau_ca_chi_them()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'tien_le_dau_ca là sổ chỉ thêm — không % được', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END $$;

DROP TRIGGER IF EXISTS trg_tien_le_dau_ca_chi_them ON public.tien_le_dau_ca;
CREATE TRIGGER trg_tien_le_dau_ca_chi_them
    BEFORE UPDATE OR DELETE ON public.tien_le_dau_ca
    FOR EACH ROW EXECUTE FUNCTION public.tien_le_dau_ca_chi_them();
DROP TRIGGER IF EXISTS trg_tien_le_dau_ca_khong_truncate ON public.tien_le_dau_ca;
CREATE TRIGGER trg_tien_le_dau_ca_khong_truncate
    BEFORE TRUNCATE ON public.tien_le_dau_ca
    FOR EACH STATEMENT EXECUTE FUNCTION public.tien_le_dau_ca_chi_them();

ALTER TABLE public.tien_le_dau_ca ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tien_le_dau_ca_select_own_clinic ON public.tien_le_dau_ca;
CREATE POLICY tien_le_dau_ca_select_own_clinic ON public.tien_le_dau_ca
    FOR SELECT TO authenticated USING (clinic_id IN (SELECT current_clinic_ids()));
GRANT SELECT ON public.tien_le_dau_ca TO authenticated;
GRANT SELECT, INSERT ON public.tien_le_dau_ca TO service_role;
