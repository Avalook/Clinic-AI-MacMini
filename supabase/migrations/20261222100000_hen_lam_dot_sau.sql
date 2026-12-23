-- Q4 tài chính chặng 5 (Tuyền chốt 22/12/2026): "Dịch vụ đã về còn chờ" ở Việc tồn.
--
-- Dịch vụ ĐÃ THU mà khách về chưa làm có ba nhánh: [Đã làm — quên bấm] (dẫn sang
-- phòng, phòng tự bấm), [Khách không làm] (bỏ chỉ định, tiền vào ví), [Làm đợt sau].
-- Nhánh cuối không đổi tiền, không đổi chỉ định (tiền vẫn là "nhận trước"; khách quay
-- lại thì bàn khám [Làm hôm nay] như cũ) — chỉ là SỰ VIỆC "đã hẹn khách": ai, lúc
-- nào, ghi chú. Dòng còn hiệu lực thì dịch vụ ấy rời danh sách chờ xử lý. Bỏ hẹn =
-- đóng dòng (bo_luc/bo_boi/ly_do_bo), không xoá — hoàn tác được, có dấu vết.
--
-- Chạy lại được (IF NOT EXISTS / CREATE OR REPLACE), không BEGIN/COMMIT.

CREATE TABLE IF NOT EXISTS public.hen_lam_dot_sau (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    clinic_id        uuid NOT NULL REFERENCES public.clinic (id) ON DELETE RESTRICT,
    service_order_id uuid NOT NULL REFERENCES public.service_order (id) ON DELETE RESTRICT,
    ghi_chu          text CHECK (ghi_chu IS NULL OR char_length(btrim(ghi_chu)) <= 500),
    boi              uuid NOT NULL REFERENCES public.staff (id),
    luc              timestamptz NOT NULL DEFAULT now(),
    bo_luc           timestamptz,
    bo_boi           uuid REFERENCES public.staff (id),
    ly_do_bo         text CHECK (ly_do_bo IS NULL OR char_length(btrim(ly_do_bo)) <= 500),
    CONSTRAINT hen_lam_dot_sau_bo_du CHECK ((bo_luc IS NULL) = (bo_boi IS NULL))
);

-- Một chỉ định một lần hẹn còn hiệu lực: hai người bấm cùng lúc thì một người thắng.
CREATE UNIQUE INDEX IF NOT EXISTS ux_hen_lam_dot_sau_con_hieu_luc
    ON public.hen_lam_dot_sau (clinic_id, service_order_id) WHERE bo_luc IS NULL;

COMMENT ON TABLE public.hen_lam_dot_sau IS
'Dịch vụ đã thu, khách về chưa làm, đã hẹn làm đợt sau (22/12/2026, Q4). Không đổi '
'tiền / chỉ định. Bỏ hẹn = đóng dòng, không xoá.';

-- Chỉ được ĐÓNG dòng một lần; mọi cột khác giữ nguyên, không xoá.
CREATE OR REPLACE FUNCTION public.hen_lam_dot_sau_chi_dong()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'hen_lam_dot_sau: không xoá dòng — bỏ hẹn bằng lệnh bỏ hẹn'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF OLD.bo_luc IS NOT NULL
       OR (NEW.id, NEW.clinic_id, NEW.service_order_id, NEW.ghi_chu, NEW.boi, NEW.luc)
          IS DISTINCT FROM
          (OLD.id, OLD.clinic_id, OLD.service_order_id, OLD.ghi_chu, OLD.boi, OLD.luc)
    THEN
        RAISE EXCEPTION 'hen_lam_dot_sau: chỉ được đóng (bỏ hẹn) một lần'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS trg_hen_lam_dot_sau_chi_dong ON public.hen_lam_dot_sau;
CREATE TRIGGER trg_hen_lam_dot_sau_chi_dong
    BEFORE UPDATE OR DELETE ON public.hen_lam_dot_sau
    FOR EACH ROW EXECUTE FUNCTION public.hen_lam_dot_sau_chi_dong();

ALTER TABLE public.hen_lam_dot_sau ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS hen_lam_dot_sau_select_own_clinic ON public.hen_lam_dot_sau;
CREATE POLICY hen_lam_dot_sau_select_own_clinic ON public.hen_lam_dot_sau
    FOR SELECT TO service_role
    USING (clinic_id IN (SELECT current_clinic_ids()));
GRANT SELECT, INSERT, UPDATE ON public.hen_lam_dot_sau TO service_role;
