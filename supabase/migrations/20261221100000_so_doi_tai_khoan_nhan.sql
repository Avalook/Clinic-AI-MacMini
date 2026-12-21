-- Tài chính chặng 1c (kế hoạch docs/KE-HOACH-TAI-CHINH.md mục 4.2): sổ đổi tài khoản
-- nhận của lần thu.
--
-- Vì sao: `payment_cycle.tai_khoan_nhan_id` bị GHI ĐÈ khi quầy bấm "Đổi tài khoản"
-- (tai_khoan_nhan_service.doi_cho_lan_thu) hoặc đổi hình thức sang CK có chọn tài
-- khoản (doi_hinh_thuc_service.doi). Báo cáo ngày cũ theo tài khoản vì vậy nhảy theo
-- tài khoản MỚI. Từ nay mỗi lần đổi để lại một dòng (cũ → mới, lúc); dòng tiền
-- (tai_chinh/doc/dong_tien.py) tính tài khoản LÚC thu và cặp ra/vào ở ngày đổi.
--
-- Ghi bằng trigger trên chính payment_cycle (không ghi từ Python): hai đường đổi
-- đều đi qua UPDATE cột này, nên không đường nào sót. Người đổi KHÔNG ở đây — trigger
-- không biết; xem sự kiện `payment.receiving_account_changed` / `payment.method_changed`.
-- Nạp lại lịch sử từ event_log (`payment.receiving_account_changed` có cũ/mới); đổi
-- tài khoản qua "đổi hình thức" trước migration này không để lại cũ/mới → không nạp.
--
-- Chạy lại được.

CREATE TABLE IF NOT EXISTS public.payment_cycle_doi_tai_khoan (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    clinic_id      uuid NOT NULL REFERENCES public.clinic (id) ON DELETE RESTRICT,
    cycle_id       uuid NOT NULL,
    -- NULL = chưa gắn tài khoản (phiếu cũ trước 31/10/2026, hoặc gắn lần đầu).
    tai_khoan_cu   uuid REFERENCES public.tai_khoan_nhan (id) ON DELETE RESTRICT,
    tai_khoan_moi  uuid REFERENCES public.tai_khoan_nhan (id) ON DELETE RESTRICT,
    luc            timestamptz NOT NULL DEFAULT now(),
    nguon          text NOT NULL DEFAULT 'TRIGGER'
                   CHECK (nguon IN ('TRIGGER', 'NAP_TU_EVENT_LOG')),
    CONSTRAINT payment_cycle_doi_tai_khoan_cycle_fkey
        FOREIGN KEY (cycle_id, clinic_id)
        REFERENCES public.payment_cycle (payment_cycle_id, clinic_id)
        ON DELETE RESTRICT,
    CONSTRAINT payment_cycle_doi_tai_khoan_khac_cu
        CHECK (tai_khoan_cu IS DISTINCT FROM tai_khoan_moi)
);

CREATE INDEX IF NOT EXISTS ix_payment_cycle_doi_tai_khoan_cycle
    ON public.payment_cycle_doi_tai_khoan (clinic_id, cycle_id, id);
CREATE INDEX IF NOT EXISTS ix_payment_cycle_doi_tai_khoan_luc
    ON public.payment_cycle_doi_tai_khoan (clinic_id, luc);

COMMENT ON TABLE public.payment_cycle_doi_tai_khoan IS
'Sổ đổi tài khoản nhận của lần thu (tài chính 1c, 21/12/2026). payment_cycle.tai_khoan_nhan_id = tài khoản HIỆN TẠI; tài khoản lúc t = tai_khoan_cu của dòng đầu tiên có luc > t, không có thì hiện tại. Trigger ghi, chỉ thêm.';

-- ── Chỉ thêm ─────────────────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION public.payment_cycle_doi_tai_khoan_chi_them()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'payment_cycle_doi_tai_khoan là sổ chỉ thêm — không % được', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END $$;

DROP TRIGGER IF EXISTS trg_payment_cycle_doi_tai_khoan_chi_them
    ON public.payment_cycle_doi_tai_khoan;
CREATE TRIGGER trg_payment_cycle_doi_tai_khoan_chi_them
    BEFORE UPDATE OR DELETE ON public.payment_cycle_doi_tai_khoan
    FOR EACH ROW EXECUTE FUNCTION public.payment_cycle_doi_tai_khoan_chi_them();
DROP TRIGGER IF EXISTS trg_payment_cycle_doi_tai_khoan_khong_truncate
    ON public.payment_cycle_doi_tai_khoan;
CREATE TRIGGER trg_payment_cycle_doi_tai_khoan_khong_truncate
    BEFORE TRUNCATE ON public.payment_cycle_doi_tai_khoan
    FOR EACH STATEMENT EXECUTE FUNCTION public.payment_cycle_doi_tai_khoan_chi_them();

-- ── Ghi sổ mỗi lần payment_cycle.tai_khoan_nhan_id đổi ───────────────────
CREATE OR REPLACE FUNCTION public.payment_cycle_ghi_doi_tai_khoan()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO public.payment_cycle_doi_tai_khoan
        (clinic_id, cycle_id, tai_khoan_cu, tai_khoan_moi)
    VALUES (NEW.clinic_id, NEW.payment_cycle_id,
            OLD.tai_khoan_nhan_id, NEW.tai_khoan_nhan_id);
    RETURN NULL;
END $$;

DROP TRIGGER IF EXISTS trg_payment_cycle_ghi_doi_tai_khoan ON public.payment_cycle;
CREATE TRIGGER trg_payment_cycle_ghi_doi_tai_khoan
    AFTER UPDATE OF tai_khoan_nhan_id ON public.payment_cycle
    FOR EACH ROW
    WHEN (OLD.tai_khoan_nhan_id IS DISTINCT FROM NEW.tai_khoan_nhan_id)
    EXECUTE FUNCTION public.payment_cycle_ghi_doi_tai_khoan();

-- ── Nạp lịch sử đã có trong event_log (một lần, chạy lại không nhân đôi) ──
INSERT INTO public.payment_cycle_doi_tai_khoan
    (clinic_id, cycle_id, tai_khoan_cu, tai_khoan_moi, luc, nguon)
SELECT pc.clinic_id, pc.payment_cycle_id, cu.id, moi.id, e.occurred_at,
       'NAP_TU_EVENT_LOG'
  FROM public.event_log e
  JOIN public.payment_cycle pc ON pc.payment_cycle_id = e.aggregate_id
  -- Tài khoản đã bị xoá (không còn) thì coi như NULL; khác phòng khám thì bỏ.
  LEFT JOIN public.tai_khoan_nhan cu
         ON cu.id::text = e.payload ->> 'tai_khoan_cu' AND cu.clinic_id = pc.clinic_id
  LEFT JOIN public.tai_khoan_nhan moi
         ON moi.id::text = e.payload ->> 'tai_khoan_moi' AND moi.clinic_id = pc.clinic_id
 WHERE e.event_type = 'payment.receiving_account_changed'
   AND e.aggregate_type = 'payment_cycle'
   AND cu.id IS DISTINCT FROM moi.id
   AND NOT EXISTS (SELECT 1 FROM public.payment_cycle_doi_tai_khoan d
                    WHERE d.clinic_id = pc.clinic_id
                      AND d.cycle_id = pc.payment_cycle_id
                      AND d.nguon = 'NAP_TU_EVENT_LOG'
                      AND d.luc = e.occurred_at)
 ORDER BY e.occurred_at;

-- ── Quyền — đọc trong phòng khám của mình; chỉ trigger ghi ────────────────
ALTER TABLE public.payment_cycle_doi_tai_khoan ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS payment_cycle_doi_tai_khoan_select_own_clinic
    ON public.payment_cycle_doi_tai_khoan;
CREATE POLICY payment_cycle_doi_tai_khoan_select_own_clinic
    ON public.payment_cycle_doi_tai_khoan
    FOR SELECT TO authenticated USING (clinic_id IN (SELECT current_clinic_ids()));
GRANT SELECT ON public.payment_cycle_doi_tai_khoan TO authenticated;
GRANT SELECT, INSERT ON public.payment_cycle_doi_tai_khoan TO service_role;
