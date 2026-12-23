-- Giữ giá của việc đã làm (soát tài chính 23/12/2026).
--
-- Trước đây dịch vụ làm xong mà chưa thu đọc bảng giá HIỆN HÀNH: sửa bảng giá thì nợ
-- của khách và doanh thu của việc đã làm đổi theo; tắt dòng giá thì mất cả khoản.
--
--   1. Chỉ định: chụp giá lúc bấm "Đã làm xong"; hoàn tác "xong" thì bỏ giá chụp.
--   2. Dịch vụ khám: chụp giá lúc tick, như phụ thu và vật tư.
--   3. Buổi lẻ của liệu trình còn thiếu tiền mà huỷ thì KHÔNG giữ trong gói: gói tính
--      theo buổi trọn, giữ một buổi mới trả một phần là cho khách nợ mà không ai đòi.
--
-- Dữ liệu cũ không điền lại: dòng chưa có giá chụp vẫn đọc bảng giá như trước.

ALTER TABLE public.service_order
    ADD COLUMN IF NOT EXISTS gia_luc_xong numeric(12,0);
COMMENT ON COLUMN public.service_order.gia_luc_xong IS
    'Giá phòng khám thu tại lúc làm xong. NULL = chưa xong, hoặc lúc ấy chưa có đúng một giá.';

ALTER TABLE public.luot_phi_kham
    ADD COLUMN IF NOT EXISTS don_gia numeric(12,0);
COMMENT ON COLUMN public.luot_phi_kham.don_gia IS
    'Giá dịch vụ khám tại lúc tick. NULL = lúc ấy chưa có giá, đọc bảng giá.';

-- Cùng luật với ``bill_service.giai_gia``: mọi dòng giá đang bật phải do phòng khám thu
-- và cùng một giá; khác đi thì để NULL, quầy vẫn báo như cũ.
CREATE OR REPLACE FUNCTION public.service_order_chup_gia_xong()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public
AS $$
BEGIN
    IF NEW.execution_status IS DISTINCT FROM 'COMPLETED' THEN
        NEW.gia_luc_xong := NULL;
        RETURN NEW;
    END IF;
    IF TG_OP = 'UPDATE' AND OLD.execution_status = 'COMPLETED' THEN
        NEW.gia_luc_xong := OLD.gia_luc_xong;
        RETURN NEW;
    END IF;
    SELECT CASE WHEN count(DISTINCT p.unit_price) = 1
                 AND bool_and(coalesce(p.billing_owner, 'CLINIC') = 'CLINIC')
                THEN min(p.unit_price) END
      INTO NEW.gia_luc_xong
      FROM public.service_price p
     WHERE p.clinic_id = NEW.clinic_id AND p.service_code = NEW.service_code
       AND p.active AND p."group" = 'dich_vu';
    RETURN NEW;
END;
$$;

-- Tên bắt đầu bằng "trg_" để chạy SAU service_order_dong_bo_trang_thai (trigger cùng
-- thời điểm chạy theo thứ tự tên): đường "xong" cũ (đối tác lấy mẫu) chỉ ghi
-- exec_status, trigger kia mới đặt execution_status — nên phải bắt cả exec_status.
DROP TRIGGER IF EXISTS service_order_chup_gia_xong ON public.service_order;
DROP TRIGGER IF EXISTS trg_service_order_chup_gia_xong ON public.service_order;
CREATE TRIGGER trg_service_order_chup_gia_xong
    BEFORE INSERT OR UPDATE OF exec_status, execution_status, gia_luc_xong
    ON public.service_order
    FOR EACH ROW EXECUTE FUNCTION public.service_order_chup_gia_xong();

CREATE OR REPLACE FUNCTION public.luot_phi_kham_chup_gia()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public
AS $$
BEGIN
    SELECT p.unit_price INTO NEW.don_gia
      FROM public.service_price p
     WHERE p.clinic_id = NEW.clinic_id AND p.id = NEW.service_price_id;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS luot_phi_kham_chup_gia ON public.luot_phi_kham;
CREATE TRIGGER luot_phi_kham_chup_gia
    BEFORE INSERT ON public.luot_phi_kham
    FOR EACH ROW EXECUTE FUNCTION public.luot_phi_kham_chup_gia();

-- Thân cũ (20261031110000) + điều kiện "đã trả đủ".
CREATE OR REPLACE FUNCTION public.lieu_trinh_giu_tien_cua_chi_dinh(p_clinic uuid, p_order uuid)
RETURNS uuid
LANGUAGE sql STABLE
SET search_path = public
AS $$
    SELECT CASE WHEN x.go_cach = 'TU_DONG' THEN x.lieu_trinh_id END
      FROM (SELECT b.lieu_trinh_id, b.go_cach
              FROM public.lieu_trinh_buoi b
             WHERE b.clinic_id = p_clinic AND b.service_order_id = p_order
             ORDER BY (b.go_luc IS NULL) DESC, b.gan_luc DESC, b.id DESC
             LIMIT 1) x
      JOIN public.service_order o ON o.clinic_id = p_clinic AND o.id = p_order
     WHERE NOT public.lieu_trinh_chi_dinh_song(
               o.exec_status, o.execution_status, o.selection_status)
       -- Còn phần thiếu chưa ai trả nốt → tiền về ví như dịch vụ thường.
       AND NOT EXISTS (
           SELECT 1
             FROM public.payment_bill_line bl
             JOIN public.payment_cycle c
               ON c.clinic_id = bl.clinic_id AND c.payment_cycle_id = bl.payment_cycle_id
              AND c.status IN ('PAID', 'PENDING_VERIFICATION')
            WHERE bl.clinic_id = p_clinic AND bl.source_type = 'service_order'
              AND bl.source_id = p_order::text AND bl.con_no > 0
              AND NOT EXISTS (
                  SELECT 1
                    FROM public.payment_bill_line con
                    JOIN public.payment_cycle cc
                      ON cc.clinic_id = con.clinic_id
                     AND cc.payment_cycle_id = con.payment_cycle_id
                   WHERE con.tra_cho = bl.id
                     AND cc.status IN ('PAID', 'PENDING_VERIFICATION')));
$$;

--   4. Giá trị từng buổi dùng tiền trả trước, theo số tiền THẬT đã trả. Gói có giảm
--      giá: các buổi đầu theo đơn giá chốt, phần giảm dồn vào buổi cuối của lần trả ấy
--      — đúng cách quyết toán khi dừng ("đã dùng N buổi × đơn giá, hoàn phần còn lại").
--      Buổi chưa có lần trả nào phủ (phiếu trả trước bị huỷ) thì theo đơn giá chốt.
CREATE OR REPLACE FUNCTION public.lieu_trinh_gia_buoi(p_clinic uuid, p_lt uuid)
RETURNS TABLE (order_id uuid, gia numeric)
LANGUAGE sql STABLE
SET search_path = public
AS $$
    WITH dong AS (
        SELECT bl.id, bl.source_id AS nhom, bl.quantity AS sl, false AS le,
               bl.line_total AS tien, coalesce(c.paid_at, 'infinity') AS luc
          FROM public.lieu_trinh_tra_truoc t
          JOIN public.payment_bill_line bl
            ON bl.clinic_id = t.clinic_id AND bl.source_type = 'lieu_trinh'
           AND bl.source_id = t.id::text AND bl.billing_owner = 'CLINIC'
          JOIN public.payment_cycle c
            ON c.clinic_id = bl.clinic_id AND c.payment_cycle_id = bl.payment_cycle_id
           AND c.status IN ('PAID', 'PENDING_VERIFICATION')
         WHERE t.clinic_id = p_clinic AND t.lieu_trinh_id = p_lt
        UNION ALL
        SELECT bl.id, bl.source_id, bl.quantity, true, bl.line_total, g.giu_paid_at
          FROM public.lieu_trinh_dong_giu(p_clinic, p_lt) g
          JOIN public.payment_bill_line bl
            ON bl.clinic_id = p_clinic AND bl.id = g.giu_line_id
    ), lan AS (
        -- Buổi lẻ trả làm nhiều lần (trả thiếu rồi trả nốt) vẫn là MỘT buổi.
        SELECT d.nhom, min(d.luc) AS luc,
               CASE WHEN bool_or(d.le) THEN 1
                    ELSE sum(d.sl - coalesce(h.sl, 0)) END AS sl,
               sum(d.tien - coalesce(h.tien, 0)) AS tien
          FROM dong d
          LEFT JOIN LATERAL (
              SELECT sum(rl.quantity) AS sl, sum(rl.amount) AS tien
                FROM public.payment_refund_line rl
                JOIN public.payment_refund r
                  ON r.clinic_id = rl.clinic_id AND r.refund_id = rl.refund_id
               WHERE rl.clinic_id = p_clinic AND rl.payment_bill_line_id = d.id
                 AND r.status IN ('PENDING', 'COMPLETED')) h ON true
         GROUP BY d.nhom
    ), khoang AS (
        SELECT l.tien, sum(l.sl) OVER (ORDER BY l.luc, l.nhom) - l.sl AS tu,
               sum(l.sl) OVER (ORDER BY l.luc, l.nhom) AS den
          FROM lan l
         WHERE l.sl > 0
    ), buoi AS (
        SELECT b.service_order_id,
               row_number() OVER (ORDER BY b.gan_luc, b.id) AS thu
          FROM public.lieu_trinh_buoi b
         WHERE b.clinic_id = p_clinic AND b.lieu_trinh_id = p_lt
           AND b.go_luc IS NULL AND b.tra_truoc
    )
    SELECT b.service_order_id,
           CASE WHEN k.tien IS NULL THEN lt.don_gia
                ELSE greatest(least(lt.don_gia, k.tien - lt.don_gia * (b.thu - k.tu - 1)), 0)
           END
      FROM buoi b
      JOIN public.lieu_trinh lt ON lt.clinic_id = p_clinic AND lt.id = p_lt
      LEFT JOIN khoang k ON b.thu > k.tu AND b.thu <= k.den;
$$;
REVOKE ALL ON FUNCTION public.lieu_trinh_gia_buoi(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.lieu_trinh_gia_buoi(uuid, uuid) TO service_role;

NOTIFY pgrst, 'reload schema';
