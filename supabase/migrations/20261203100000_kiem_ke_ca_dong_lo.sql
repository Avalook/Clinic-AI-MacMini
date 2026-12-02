-- Kiểm đầu / cuối ca ĐẾM THEO LÔ (Tuyền duyệt 02/12/2026).
--
-- Trước: mỗi (thuốc, đơn vị) một số đếm; lệch thì máy tự chia vào lô (thừa → lô nhập
-- gần nhất, thiếu → lô gần hết hạn) — không biết lô nào thật sự thiếu. Nay mỗi lô quầy
-- một số đếm, lệch ghi thẳng vào đúng lô.
--
-- Bảng phụ, không đổi `kiem_ke_ca_dong`: dòng thuốc vẫn giữ TỔNG (dem = cộng các lô),
-- nên báo cáo, chuông lệch, xuất-nhập-tồn theo ca và 65 phiếu cũ không đổi. Phiếu cũ /
-- bản sửa không có dòng lô → chốt theo cách chia cũ.
--
-- Hoàn tác (chưa có dữ liệu thật trước khi màn mới lên):
--   DROP TABLE public.kiem_ke_ca_dong_lo;
--   DROP FUNCTION public.kiem_ke_ca_dong_lo_khop_tong();

CREATE TABLE IF NOT EXISTS public.kiem_ke_ca_dong_lo (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    clinic_id        uuid NOT NULL REFERENCES public.clinic(id) ON DELETE RESTRICT,
    kiem_ke_ca_id    uuid NOT NULL,
    drug_catalog_id  uuid NOT NULL,
    don_vi           text NOT NULL,
    drug_batch_id    uuid NOT NULL REFERENCES public.drug_batch(id) ON DELETE RESTRICT,
    dem              numeric(14, 3) NOT NULL CHECK (dem >= 0),
    dem_luc          timestamptz NOT NULL,
    -- Điền lúc CHỐT: sổ của lô tại mốc đếm, lệch = đếm − sổ, phần không áp được.
    ton_may          numeric(14, 3),
    lech             numeric(14, 3),
    chua_ap          numeric(14, 3),
    CONSTRAINT kiem_ke_ca_dong_lo_thuoc_fkey
        FOREIGN KEY (kiem_ke_ca_id, drug_catalog_id, don_vi)
        REFERENCES public.kiem_ke_ca_dong (kiem_ke_ca_id, drug_catalog_id, don_vi)
        ON DELETE CASCADE,
    CONSTRAINT uq_kiem_ke_ca_dong_lo UNIQUE (kiem_ke_ca_id, drug_batch_id),
    CONSTRAINT kiem_ke_ca_dong_lo_lech_dung CHECK (
        (ton_may IS NULL) = (lech IS NULL)
        AND (lech IS NULL OR lech = dem - ton_may))
);

CREATE INDEX IF NOT EXISTS kiem_ke_ca_dong_lo_theo_phieu
    ON public.kiem_ke_ca_dong_lo (clinic_id, kiem_ke_ca_id);

COMMENT ON TABLE public.kiem_ke_ca_dong_lo IS
    'Số đếm từng LÔ quầy của một dòng kiểm ca (02/12/2026). Dòng thuốc giữ tổng = cộng các lô (ép bằng trigger cuối giao dịch); lúc chốt lệch từng lô ghi ADJUST vào đúng lô đó.';

-- Bất biến: dòng thuốc có dòng lô thì dem = cộng dem các lô. Kiểm cuối giao dịch
-- (DEFERRABLE) vì dịch vụ ghi lô rồi mới cập nhật tổng trong cùng giao dịch.
CREATE OR REPLACE FUNCTION public.kiem_ke_ca_dong_lo_khop_tong()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_phieu uuid := coalesce(NEW.kiem_ke_ca_id, OLD.kiem_ke_ca_id);
    v_thuoc uuid := coalesce(NEW.drug_catalog_id, OLD.drug_catalog_id);
    v_dv text := coalesce(NEW.don_vi, OLD.don_vi);
BEGIN
    IF EXISTS (
        SELECT 1 FROM public.kiem_ke_ca_dong d
         WHERE d.kiem_ke_ca_id = v_phieu AND d.drug_catalog_id = v_thuoc
           AND d.don_vi = v_dv
           AND EXISTS (SELECT 1 FROM public.kiem_ke_ca_dong_lo l
                        WHERE l.kiem_ke_ca_id = d.kiem_ke_ca_id
                          AND l.drug_catalog_id = d.drug_catalog_id
                          AND l.don_vi = d.don_vi)
           AND d.dem <> (SELECT sum(l.dem) FROM public.kiem_ke_ca_dong_lo l
                          WHERE l.kiem_ke_ca_id = d.kiem_ke_ca_id
                            AND l.drug_catalog_id = d.drug_catalog_id
                            AND l.don_vi = d.don_vi)
    ) THEN
        RAISE EXCEPTION 'Số đếm của thuốc phải bằng tổng số đếm các lô.'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_kiem_ke_ca_dong_lo_khop_tong ON public.kiem_ke_ca_dong_lo;
CREATE CONSTRAINT TRIGGER trg_kiem_ke_ca_dong_lo_khop_tong
    AFTER INSERT OR UPDATE OR DELETE ON public.kiem_ke_ca_dong_lo
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION public.kiem_ke_ca_dong_lo_khop_tong();

DROP TRIGGER IF EXISTS trg_kiem_ke_ca_dong_khop_tong_lo ON public.kiem_ke_ca_dong;
CREATE CONSTRAINT TRIGGER trg_kiem_ke_ca_dong_khop_tong_lo
    AFTER UPDATE OF dem ON public.kiem_ke_ca_dong
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION public.kiem_ke_ca_dong_lo_khop_tong();

ALTER TABLE public.kiem_ke_ca_dong_lo ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kiem_ke_ca_dong_lo_select_own_clinic ON public.kiem_ke_ca_dong_lo;
CREATE POLICY kiem_ke_ca_dong_lo_select_own_clinic
    ON public.kiem_ke_ca_dong_lo FOR SELECT TO authenticated
    USING (clinic_id IN (SELECT public.current_clinic_ids()));

GRANT SELECT, INSERT, UPDATE, DELETE ON public.kiem_ke_ca_dong_lo TO service_role;
GRANT SELECT ON public.kiem_ke_ca_dong_lo TO authenticated;
