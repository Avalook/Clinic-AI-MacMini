-- Tài chính chặng 1c (kế hoạch docs/KE-HOACH-TAI-CHINH.md mục 4.2): quầy lập phiếu.
--
-- Vì sao: "phiếu này thu ở cơ sở nào, ca nào, quầy nào" đang được ĐOÁN LẠI mỗi lần
-- xem (cơ sở của lượt khám, ca theo giờ thu + giờ ca hiện tại, lịch trực đọc lại).
-- Đổi giờ ca, đổi lịch trực, thu hộ lượt của cơ sở khác đều làm số cũ đổi theo.
-- Từ nay ghi một dòng LÚC TẠO phiếu thu / phiếu hoàn — sự việc, không tính lại.
--
-- Không có bảng "quầy" trong hệ thống: quầy = (cơ sở, ca, trạm theo lịch trực).
--   co_so_id  cơ sở người thu đang làm (cơ sở đã chọn ở đầu màn, không chọn = mặc định)
--   ca        ca theo giờ lập phiếu, giờ ca của chính ngày đó (gio_ca_hieu_luc)
--   tram      trạm thu ngân/xếp thuốc đang trực theo lịch đã duyệt (NULL = không trực)
--   nguon     THEO_LICH_TRUC (có trạm đang trực) | THU_NGAN_CHON (không có — chỉ có
--             cơ sở người thu chọn và giờ đồng hồ)
-- Phiếu trước migration không có dòng → bên đọc giữ cách đoán cũ.
--
-- Chạy lại được.

CREATE TABLE IF NOT EXISTS public.quay_lap_phieu (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    clinic_id         uuid NOT NULL REFERENCES public.clinic (id) ON DELETE RESTRICT,
    payment_cycle_id  uuid UNIQUE,
    refund_id         uuid UNIQUE REFERENCES public.payment_refund (refund_id)
                      ON DELETE RESTRICT,
    co_so_id          uuid NOT NULL REFERENCES public.clinic_location (id)
                      ON DELETE RESTRICT,
    ca                text NOT NULL CHECK (ca IN ('SANG', 'CHIEU', 'TOI')),
    tram              text,
    nguon             text NOT NULL CHECK (nguon IN ('THEO_LICH_TRUC', 'THU_NGAN_CHON')),
    boi               uuid NOT NULL,
    luc               timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT quay_lap_phieu_cycle_fkey
        FOREIGN KEY (payment_cycle_id, clinic_id)
        REFERENCES public.payment_cycle (payment_cycle_id, clinic_id)
        ON DELETE RESTRICT,
    CONSTRAINT quay_lap_phieu_mot_phieu
        CHECK (num_nonnulls(payment_cycle_id, refund_id) = 1),
    CONSTRAINT quay_lap_phieu_tram_theo_nguon
        CHECK ((nguon = 'THEO_LICH_TRUC') = (tram IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS ix_quay_lap_phieu_co_so_luc
    ON public.quay_lap_phieu (clinic_id, co_so_id, luc);

COMMENT ON TABLE public.quay_lap_phieu IS
'Quầy lập phiếu thu / hoàn (tài chính 1c, 21/12/2026): cơ sở, ca, trạm, nguồn ghi LÚC TẠO phiếu. Chỉ thêm. Phiếu cũ không có dòng — đọc theo cách đoán cũ.';

CREATE OR REPLACE FUNCTION public.quay_lap_phieu_chi_them()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'quay_lap_phieu là sổ chỉ thêm — không % được', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END $$;

DROP TRIGGER IF EXISTS trg_quay_lap_phieu_chi_them ON public.quay_lap_phieu;
CREATE TRIGGER trg_quay_lap_phieu_chi_them
    BEFORE UPDATE OR DELETE ON public.quay_lap_phieu
    FOR EACH ROW EXECUTE FUNCTION public.quay_lap_phieu_chi_them();
DROP TRIGGER IF EXISTS trg_quay_lap_phieu_khong_truncate ON public.quay_lap_phieu;
CREATE TRIGGER trg_quay_lap_phieu_khong_truncate
    BEFORE TRUNCATE ON public.quay_lap_phieu
    FOR EACH STATEMENT EXECUTE FUNCTION public.quay_lap_phieu_chi_them();

ALTER TABLE public.quay_lap_phieu ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS quay_lap_phieu_select_own_clinic ON public.quay_lap_phieu;
CREATE POLICY quay_lap_phieu_select_own_clinic ON public.quay_lap_phieu
    FOR SELECT TO authenticated USING (clinic_id IN (SELECT current_clinic_ids()));
GRANT SELECT ON public.quay_lap_phieu TO authenticated;
GRANT SELECT, INSERT ON public.quay_lap_phieu TO service_role;
