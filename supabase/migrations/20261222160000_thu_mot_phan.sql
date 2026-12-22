-- THU MỘT PHẦN và GIỮ TIỀN THỪA VÀO VÍ (tài liệu nghiệp vụ AC03, AC04).
--
-- Lần thu ghi ĐÚNG tiền thật khách trả (`payment_cycle.amount`), nên chốt ca, dòng
-- tiền không đổi luật. Phần chưa trả nằm trên từng DÒNG phiếu:
--   con_no   phần dòng này chưa trả ở lần thu ấy (line_total = phần đã trả).
--   tra_cho  dòng trả nốt trỏ về dòng trước còn thiếu (cùng nguồn).
-- Khách trả dư muốn gửi lại: dòng `nap_vi` (nguồn = chính lần thu) — tiền vào két,
-- không phải doanh thu, sổ nghĩa vụ đưa vào ví.
--
-- Chạy lại được, không BEGIN/COMMIT.

-- ── 1. Cột mới ─────────────────────────────────────────────────────────────
ALTER TABLE public.payment_bill_line
    ADD COLUMN IF NOT EXISTS con_no numeric(14, 0) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS tra_cho uuid
        REFERENCES public.payment_bill_line (id) ON DELETE RESTRICT;
COMMENT ON COLUMN public.payment_bill_line.con_no IS
    'Phần dòng này khách CHƯA trả ở lần thu đó (đồng). line_total là phần đã trả.';
COMMENT ON COLUMN public.payment_bill_line.tra_cho IS
    'Dòng trả nốt: trỏ về dòng trước còn thiếu của cùng nguồn. NULL = dòng gốc.';

ALTER TABLE public.payment_cycle
    ADD COLUMN IF NOT EXISTS con_no numeric(14, 0) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS gui_vi numeric(14, 0) NOT NULL DEFAULT 0;
COMMENT ON COLUMN public.payment_cycle.con_no IS
    'Hoá đơn lần này còn thiếu bao nhiêu (tổng con_no các dòng).';
COMMENT ON COLUMN public.payment_cycle.gui_vi IS
    'Phần tiền khách trả dư gửi vào ví ở lần thu này (dòng nap_vi).';

CREATE INDEX IF NOT EXISTS idx_payment_bill_line_con_no
    ON public.payment_bill_line (clinic_id, visit_id) WHERE con_no > 0;
CREATE INDEX IF NOT EXISTS idx_payment_bill_line_tra_cho
    ON public.payment_bill_line (tra_cho) WHERE tra_cho IS NOT NULL;

-- ── 2. Ràng buộc ───────────────────────────────────────────────────────────
ALTER TABLE public.payment_bill_line
    DROP CONSTRAINT IF EXISTS payment_bill_line_source_type_check;
ALTER TABLE public.payment_bill_line
    ADD CONSTRAINT payment_bill_line_source_type_check
    CHECK (source_type = ANY (ARRAY['exam', 'service_order', 'prescription',
                                    'phu_thu', 'vat_tu', 'lieu_trinh', 'nap_vi']));
ALTER TABLE public.payment_bill_line
    DROP CONSTRAINT IF EXISTS payment_bill_line_kind_khop_nguon;
ALTER TABLE public.payment_bill_line
    ADD CONSTRAINT payment_bill_line_kind_khop_nguon
    CHECK (
        (kind = 'thuoc' AND source_type = 'prescription')
        OR (kind = 'dich_vu'
            AND source_type IN ('exam', 'service_order', 'phu_thu', 'vat_tu',
                                'lieu_trinh', 'nap_vi'))
    ) NOT VALID;

ALTER TABLE public.payment_bill_line
    DROP CONSTRAINT IF EXISTS payment_bill_line_giam_khop;
ALTER TABLE public.payment_bill_line
    ADD CONSTRAINT payment_bill_line_giam_khop CHECK (
        discount_allocated >= 0
        AND (discount_allocated + con_no = 0
             OR (unit_price IS NOT NULL AND line_total IS NOT NULL
                 AND billing_owner = 'CLINIC'
                 AND line_total + discount_allocated + con_no
                     = round(quantity * unit_price))));
-- Thiếu tiền chỉ ở dịch vụ / phí khám / phụ thu: vật tư, liệu trình trả trước,
-- thuốc phải trả đủ (hàng đã giao, số buổi tính theo tiền đã trả).
ALTER TABLE public.payment_bill_line
    DROP CONSTRAINT IF EXISTS payment_bill_line_con_no_hop_le;
ALTER TABLE public.payment_bill_line
    ADD CONSTRAINT payment_bill_line_con_no_hop_le CHECK (
        con_no >= 0
        AND ((con_no = 0 AND tra_cho IS NULL)
             OR source_type IN ('exam', 'service_order', 'phu_thu')));

ALTER TABLE public.payment_cycle
    DROP CONSTRAINT IF EXISTS payment_cycle_thieu_du_hop_le;
ALTER TABLE public.payment_cycle
    ADD CONSTRAINT payment_cycle_thieu_du_hop_le CHECK (
        con_no >= 0 AND gui_vi >= 0 AND (con_no = 0 OR gui_vi = 0)
        AND (con_no + gui_vi = 0 OR kind = 'dich_vu'));
ALTER TABLE public.payment_cycle
    DROP CONSTRAINT IF EXISTS payment_cycle_giam_gia_khop;
ALTER TABLE public.payment_cycle
    ADD CONSTRAINT payment_cycle_giam_gia_khop CHECK (
        (discount_amount = 0
            AND discount_type IS NULL AND discount_value IS NULL
            AND discount_reason IS NULL AND discount_by IS NULL
            AND original_amount IS NULL)
        OR
        (discount_amount > 0
            AND discount_type IN ('AMOUNT', 'PERCENT')
            AND discount_value > 0
            AND (discount_type <> 'PERCENT' OR discount_value <= 100)
            AND btrim(coalesce(discount_reason, '')) <> ''
            AND discount_by IS NOT NULL
            AND original_amount IS NOT NULL
            AND discount_amount <= original_amount
            AND amount = original_amount - discount_amount - con_no + gui_vi));

-- ── 3. Một dòng một lần phủ — trừ dòng TRẢ NỐT của đúng phần còn thiếu ──────
-- Nguyên văn bản 20261008110000 + nhánh `tra_cho`.
CREATE OR REPLACE FUNCTION public.payment_bill_line_mot_lan_phu()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    trung uuid;
    cha record;
BEGIN
    IF NEW.billing_owner <> 'CLINIC'
       OR NEW.source_type NOT IN ('service_order', 'exam', 'phu_thu', 'vat_tu',
                                  'lieu_trinh') THEN
        RETURN NEW;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(
        'payment_bill_line_phu|' || NEW.clinic_id::text || '|' || NEW.source_type
        || '|' || NEW.source_id, 0));
    IF NEW.tra_cho IS NOT NULL THEN
        SELECT bl.con_no, bl.source_type, bl.source_id INTO cha
          FROM public.payment_bill_line bl
          JOIN public.payment_cycle c
            ON c.clinic_id = bl.clinic_id AND c.payment_cycle_id = bl.payment_cycle_id
         WHERE bl.id = NEW.tra_cho AND bl.clinic_id = NEW.clinic_id
           AND c.status IN ('PENDING_VERIFICATION', 'PAID');
        IF NOT FOUND OR cha.source_type <> NEW.source_type
           OR cha.source_id <> NEW.source_id
           OR round(NEW.quantity * NEW.unit_price) > cha.con_no THEN
            RAISE EXCEPTION 'payment_bill_line: dòng trả nốt không khớp phần còn thiếu'
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'payment_bill_line_tra_not_khop';
        END IF;
        SELECT bl.payment_cycle_id INTO trung
          FROM public.payment_bill_line bl
          JOIN public.payment_cycle c
            ON c.clinic_id = bl.clinic_id AND c.payment_cycle_id = bl.payment_cycle_id
         WHERE bl.tra_cho = NEW.tra_cho
           AND c.status IN ('PENDING_VERIFICATION', 'PAID')
         LIMIT 1;
    ELSE
        SELECT bl.payment_cycle_id INTO trung
          FROM public.payment_bill_line bl
          JOIN public.payment_cycle c
            ON c.clinic_id = bl.clinic_id AND c.payment_cycle_id = bl.payment_cycle_id
         WHERE bl.clinic_id = NEW.clinic_id
           AND bl.source_type = NEW.source_type
           AND bl.source_id = NEW.source_id
           AND bl.billing_owner = 'CLINIC'
           AND c.status IN ('PENDING_VERIFICATION', 'PAID')
           -- Tiền khám đã HOÀN HẾT (06/10/2026, E5/E7) không còn giữ phủ.
           AND NOT (bl.source_type = 'exam' AND coalesce((
                   SELECT sum(rl.quantity)
                     FROM public.payment_refund_line rl
                     JOIN public.payment_refund r
                       ON r.refund_id = rl.refund_id AND r.clinic_id = rl.clinic_id
                    WHERE rl.clinic_id = bl.clinic_id
                      AND rl.payment_bill_line_id = bl.id
                      AND r.status IN ('PENDING', 'COMPLETED')), 0) >= bl.quantity)
         LIMIT 1;
    END IF;
    IF trung IS NOT NULL THEN
        RAISE EXCEPTION
            'payment_bill_line: % % đã nằm trong lần thu % — không thu hai lần',
            NEW.source_type, NEW.source_id, trung
            USING ERRCODE = 'unique_violation',
                  CONSTRAINT = 'payment_bill_line_mot_lan_phu';
    END IF;
    RETURN NEW;
END $$;

-- ── 4. Không huỷ lần thu đã có lần trả nốt sau nó; con_no / gui_vi không sửa ─
CREATE OR REPLACE FUNCTION public.payment_cycle_giu_chuoi_tra_not()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.con_no IS DISTINCT FROM OLD.con_no
       OR NEW.gui_vi IS DISTINCT FROM OLD.gui_vi THEN
        RAISE EXCEPTION 'payment_cycle: con_no / gui_vi ghi một lần, không sửa'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF NEW.status IN ('VOIDED', 'CANCELLED')
       AND OLD.status IN ('PAID', 'PENDING_VERIFICATION') AND EXISTS (
           SELECT 1 FROM public.payment_bill_line cha
             JOIN public.payment_bill_line con ON con.tra_cho = cha.id
             JOIN public.payment_cycle c
               ON c.clinic_id = con.clinic_id
              AND c.payment_cycle_id = con.payment_cycle_id
            WHERE cha.clinic_id = OLD.clinic_id
              AND cha.payment_cycle_id = OLD.payment_cycle_id
              AND c.status IN ('PAID', 'PENDING_VERIFICATION')) THEN
        RAISE EXCEPTION 'Khách đã trả nốt phần thiếu ở lần thu sau — hoàn tác lần sau trước'
            USING ERRCODE = 'restrict_violation',
                  CONSTRAINT = 'payment_cycle_con_lan_tra_not';
    END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS trg_payment_cycle_giu_chuoi_tra_not ON public.payment_cycle;
CREATE TRIGGER trg_payment_cycle_giu_chuoi_tra_not
    BEFORE UPDATE ON public.payment_cycle
    FOR EACH ROW EXECUTE FUNCTION public.payment_cycle_giu_chuoi_tra_not();

-- ── 5. MỘT nơi trả lời "dòng nào còn thiếu bao nhiêu" ───────────────────────
-- Quầy (còn phải thu), sổ doanh thu (giá trị đủ của dịch vụ) và sổ nghĩa vụ
-- (khách nợ) cùng đọc khung nhìn này. Hết thiếu khi: đã có lần trả nốt còn hiệu
-- lực · việc đã bỏ / không làm · đã hoàn hết tiền của nguồn · phí khám mặc định bị
-- dịch vụ khám tick sau thay (M6).
CREATE OR REPLACE VIEW public.payment_dong_con_thieu
WITH (security_invoker = true) AS
SELECT bl.clinic_id, bl.id AS line_id, bl.source_type, bl.source_id,
       coalesce(o.visit_id, op.visit_id, bl.visit_id) AS visit_id,
       bl.name_snapshot, bl.con_no, op.id AS order_id, bl.created_at
  FROM public.payment_bill_line bl
  JOIN public.payment_cycle c
    ON c.clinic_id = bl.clinic_id AND c.payment_cycle_id = bl.payment_cycle_id
  LEFT JOIN public.service_order o
    ON bl.source_type = 'service_order' AND o.clinic_id = bl.clinic_id
   AND o.id = CASE WHEN bl.source_type = 'service_order' THEN bl.source_id::uuid END
  LEFT JOIN public.luot_phu_thu p
    ON bl.source_type = 'phu_thu' AND p.clinic_id = bl.clinic_id
   AND p.id = CASE WHEN bl.source_type = 'phu_thu' THEN bl.source_id::uuid END
  LEFT JOIN public.service_order op
    ON op.clinic_id = p.clinic_id AND op.id = p.service_order_id
 WHERE bl.con_no > 0 AND bl.billing_owner = 'CLINIC'
   AND c.status IN ('PAID', 'PENDING_VERIFICATION')
   AND NOT EXISTS (
       SELECT 1 FROM public.payment_bill_line con
         JOIN public.payment_cycle cc
           ON cc.clinic_id = con.clinic_id
          AND cc.payment_cycle_id = con.payment_cycle_id
        WHERE con.tra_cho = bl.id
          AND cc.status IN ('PAID', 'PENDING_VERIFICATION'))
   AND CASE bl.source_type
       WHEN 'service_order' THEN
           o.exec_status NOT IN ('cancelled', 'not_performed')
           AND coalesce(o.execution_status, '') <> 'CANCELLED'
       WHEN 'phu_thu' THEN
           p.bo_luc IS NULL
           AND op.exec_status NOT IN ('cancelled', 'not_performed')
           AND coalesce(op.execution_status, '') <> 'CANCELLED'
       ELSE CASE WHEN bl.source_id LIKE 'exam-%-selected-%' THEN EXISTS (
               SELECT 1 FROM public.luot_phi_kham k
                WHERE k.clinic_id = bl.clinic_id AND k.visit_id = bl.visit_id
                  AND k.bo_luc IS NULL
                  AND bl.source_id = 'exam-' || k.visit_id::text || '-selected-'
                                     || k.service_price_id::text)
            ELSE NOT EXISTS (
               SELECT 1 FROM public.luot_phi_kham k
                WHERE k.clinic_id = bl.clinic_id AND k.visit_id = bl.visit_id
                  AND k.bo_luc IS NULL AND k.chon_luc > bl.created_at)
            END
       END
   AND NOT EXISTS (
       SELECT 1
         FROM (SELECT sum(x.line_total) AS thu, sum(coalesce(h.tien, 0)) AS hoan
                 FROM public.payment_bill_line x
                 JOIN public.payment_cycle xc
                   ON xc.clinic_id = x.clinic_id
                  AND xc.payment_cycle_id = x.payment_cycle_id
                 LEFT JOIN LATERAL (
                      SELECT sum(rl.amount) AS tien
                        FROM public.payment_refund_line rl
                        JOIN public.payment_refund r
                          ON r.clinic_id = rl.clinic_id AND r.refund_id = rl.refund_id
                       WHERE rl.clinic_id = x.clinic_id
                         AND rl.payment_bill_line_id = x.id
                         AND r.status IN ('PENDING', 'COMPLETED')) h ON true
                WHERE x.clinic_id = bl.clinic_id AND x.source_type = bl.source_type
                  AND x.source_id = bl.source_id
                  AND xc.status IN ('PAID', 'PENDING_VERIFICATION')) t
        WHERE t.hoan > 0 AND t.hoan >= t.thu);

REVOKE ALL ON public.payment_dong_con_thieu FROM PUBLIC;
DO $$
DECLARE vai text;
BEGIN
    FOREACH vai IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = vai) THEN
            EXECUTE format('REVOKE ALL ON public.payment_dong_con_thieu FROM %I', vai);
        END IF;
    END LOOP;
END $$;

-- Hoàn dòng khách TRẢ THIẾU: hoàn theo tiền thật đã trả (line_total), như dòng có giảm
-- giá. Trước đây đòi đúng số lượng × đơn giá → khách trả một phần rồi bỏ dịch vụ thì
-- không hoàn được. Chỉ khác bản 20261013100000 ở điều kiện con_no.
CREATE OR REPLACE FUNCTION public.payment_refund_line_guard()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    dong record;
    hoan record;
    da_hoan numeric;
    da_hoan_tien numeric;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'payment_refund_line chỉ thêm (%)', TG_OP
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    -- Khoá theo ĐÚNG thứ tự của service (review CP5 P1-B): lần thu → khoản
    -- hoàn, RỒI mới đọc trạng thái.
    PERFORM 1 FROM public.payment_cycle
      WHERE payment_cycle_id = NEW.payment_cycle_id AND clinic_id = NEW.clinic_id
      FOR UPDATE;
    SELECT payment_cycle_id, status INTO hoan FROM public.payment_refund
     WHERE refund_id = NEW.refund_id AND clinic_id = NEW.clinic_id
     FOR UPDATE;
    IF hoan.payment_cycle_id IS DISTINCT FROM NEW.payment_cycle_id
       OR hoan.status NOT IN ('PENDING', 'COMPLETED') THEN
        RAISE EXCEPTION 'Dòng hoàn phải thuộc đúng lần thu của khoản hoàn còn mở'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT quantity, unit_price, line_total, discount_allocated, con_no, billing_owner
      INTO dong
      FROM public.payment_bill_line
     WHERE id = NEW.payment_bill_line_id AND clinic_id = NEW.clinic_id;
    IF dong.billing_owner IS DISTINCT FROM 'CLINIC' OR dong.unit_price IS NULL THEN
        RAISE EXCEPTION 'Chỉ hoàn dòng phòng khám đã thu có giá'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT coalesce(sum(l.quantity), 0), coalesce(sum(l.amount), 0)
      INTO da_hoan, da_hoan_tien
      FROM public.payment_refund_line l
      JOIN public.payment_refund r
        ON r.refund_id = l.refund_id AND r.clinic_id = l.clinic_id
     WHERE l.payment_bill_line_id = NEW.payment_bill_line_id
       AND l.clinic_id = NEW.clinic_id
       AND r.status IN ('PENDING', 'COMPLETED');
    IF da_hoan + NEW.quantity > dong.quantity THEN
        RAISE EXCEPTION 'Hoàn vượt số đã thu của dòng (% + % > %)',
            da_hoan, NEW.quantity, dong.quantity
            USING ERRCODE = 'check_violation';
    END IF;
    IF dong.discount_allocated = 0 AND dong.con_no = 0 THEN
        IF NEW.amount <> round(NEW.quantity * dong.unit_price) THEN
            RAISE EXCEPTION 'Số tiền hoàn phải = số lượng × đơn giá ảnh chụp'
                USING ERRCODE = 'check_violation';
        END IF;
    ELSIF da_hoan_tien + NEW.amount > dong.line_total THEN
        RAISE EXCEPTION 'Hoàn vượt số đã thu của dòng (% + % > %)',
            da_hoan_tien, NEW.amount, dong.line_total
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;

COMMENT ON VIEW public.payment_dong_con_thieu IS
    'Phần dịch vụ khách còn thiếu sau lần thu một phần — nguồn DUY NHẤT cho quầy và hai sổ tài chính.';
