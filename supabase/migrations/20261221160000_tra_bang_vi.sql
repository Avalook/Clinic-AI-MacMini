-- Tài chính chặng 3c (M8, 21/12/2026): hình thức thu `VI` — khách trả bằng số dư ví.
--
-- Lần thu `VI` không phải tiền thật: không chia phần (payment_cycle_phan), không
-- chờ xác minh, không vào dòng tiền / két / đối soát. Tiền ví đã vào két ở lần thu
-- gốc. Sổ nghĩa vụ ghi phần `vi` của khách âm đúng số đã dùng.
--
-- Ví không âm: kiểm trong cùng giao dịch, sau khoá advisory theo khách
-- (`tai_chinh/vi.py`, cùng khoá sổ nghĩa vụ) — luật ví nằm ở một hàm Python
-- (`nghia_vu.py`) nên không chép sang SQL.

ALTER TABLE public.payment_cycle
    DROP CONSTRAINT IF EXISTS payment_cycle_method_check;
ALTER TABLE public.payment_cycle
    ADD CONSTRAINT payment_cycle_method_check
    CHECK (method IN ('CASH', 'TRANSFER', 'QR', 'VI'));

-- Trả bằng ví thì ghi đã thu ngay, không chờ.
ALTER TABLE public.payment_cycle
    DROP CONSTRAINT IF EXISTS payment_cycle_vi_khong_cho;
ALTER TABLE public.payment_cycle
    ADD CONSTRAINT payment_cycle_vi_khong_cho
    CHECK (method IS DISTINCT FROM 'VI' OR status <> 'PENDING_VERIFICATION');

-- Phiếu trả bằng ví không đổi hình thức được (đổi sang tiền thật = sinh tiền
-- không có thật; đổi tiền thật sang ví = mất tiền khỏi két).
CREATE OR REPLACE FUNCTION public.payment_cycle_vi_khong_doi()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.method IS DISTINCT FROM NEW.method
       AND (OLD.method = 'VI' OR NEW.method = 'VI') THEN
        RAISE EXCEPTION 'Phiếu trả bằng ví không đổi hình thức được'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_payment_cycle_vi_khong_doi ON public.payment_cycle;
CREATE TRIGGER trg_payment_cycle_vi_khong_doi
    BEFORE UPDATE OF method ON public.payment_cycle
    FOR EACH ROW EXECUTE FUNCTION public.payment_cycle_vi_khong_doi();

-- Sổ đổi hình thức: phiếu `VI` không có hình thức hiệu lực để đổi.
CREATE OR REPLACE FUNCTION public.payment_cycle_phan_khong_vi()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.payment_cycle c
                WHERE c.payment_cycle_id = NEW.cycle_id AND c.method = 'VI') THEN
        RAISE EXCEPTION 'Phiếu trả bằng ví không chia / đổi hình thức'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_payment_cycle_phan_khong_vi ON public.payment_cycle_phan;
CREATE TRIGGER trg_payment_cycle_phan_khong_vi
    BEFORE INSERT ON public.payment_cycle_phan
    FOR EACH ROW EXECUTE FUNCTION public.payment_cycle_phan_khong_vi();

DROP TRIGGER IF EXISTS trg_payment_cycle_doi_ht_khong_vi
    ON public.payment_cycle_doi_hinh_thuc;
CREATE TRIGGER trg_payment_cycle_doi_ht_khong_vi
    BEFORE INSERT ON public.payment_cycle_doi_hinh_thuc
    FOR EACH ROW EXECUTE FUNCTION public.payment_cycle_phan_khong_vi();
