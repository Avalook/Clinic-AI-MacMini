-- SỐ ĐO TÀI CHÍNH CHẶNG 0 — CHỈ ĐỌC (docs/KE-HOACH-TAI-CHINH.md mục 6, chặng 0).
-- Tuyền chạy trên prod, dán kết quả vào PR chặng 1:
--   ssh clinic-vps-moi 'docker exec -i clinicai_db psql -U postgres -d postgres' < scripts/do-tai-chinh-chang-0.sql
-- Chỉ in mã cơ sở, tháng và con số — không in tên, mã hay SĐT khách.
\set ON_ERROR_STOP on
SET default_transaction_read_only = on;
SET statement_timeout = '30s';

-- (a) Dịch vụ phòng khám thu, ĐÃ LÀM XONG mà không nằm trong lần thu nào còn hiệu lực
--     (đã thu hoặc chuyển khoản chờ). Đây là doanh thu sổ mới sẽ ghi mà tiền chưa vào.
--     Tiền ước theo bảng giá HIỆN TẠI (chỉ định không có cột tiền — kế hoạch 3.1).
--     Tháng = lúc lần làm xong gần nhất; chỉ định cũ không có lần làm → tháng tạo.
SELECT '(a) lam xong chua thu' AS muc, c.code AS co_so,
       to_char(coalesce(lx.luc, so.created_at) AT TIME ZONE 'Asia/Ho_Chi_Minh', 'YYYY-MM')
           AS thang,
       count(*) AS so_chi_dinh,
       count(DISTINCT v.clinic_patient_id) AS so_khach,
       coalesce(sum(sp.unit_price), 0) AS tien_uoc_theo_gia_nay
  FROM public.service_order so
  JOIN public.visit v ON v.visit_id = so.visit_id
  JOIN public.clinic c ON c.id = so.clinic_id
  LEFT JOIN LATERAL (
       SELECT max(a.completed_at) AS luc FROM public.service_execution_attempt a
        WHERE a.clinic_id = so.clinic_id AND a.service_order_id = so.id
          AND a.status = 'COMPLETED') lx ON true
  LEFT JOIN public.service_price sp
         ON sp.clinic_id = so.clinic_id AND sp.service_code = so.service_code
 WHERE so.execution_status = 'COMPLETED'
   AND so.selection_status IS DISTINCT FROM 'NOT_SELECTED'
   AND coalesce(sp.billing_owner, 'CLINIC') = 'CLINIC'
   AND NOT EXISTS (
       SELECT 1 FROM public.payment_bill_line l
         JOIN public.payment_cycle pc ON pc.payment_cycle_id = l.payment_cycle_id
        WHERE l.clinic_id = so.clinic_id AND l.source_type = 'service_order'
          AND l.source_id = so.id::text
          AND pc.status IN ('PAID', 'PENDING_VERIFICATION'))
 GROUP BY 2, 3
 ORDER BY 2, 3;

-- (b) Tiền thừa "giữ lại" còn hiệu lực — sổ mới sẽ chuyển thành VÍ khách (kế hoạch 4.5).
SELECT '(b) giu lai con hieu luc' AS muc, c.code AS co_so,
       to_char(g.luc AT TIME ZONE 'Asia/Ho_Chi_Minh', 'YYYY-MM') AS thang,
       count(*) AS so_luot, coalesce(sum(g.so_tien), 0) AS tong
  FROM public.tien_thua_giu_lai g
  JOIN public.clinic c ON c.id = g.clinic_id
 WHERE g.huy_luc IS NULL
 GROUP BY 2, 3
 ORDER BY 2, 3;

-- (c) Tiền khách trả thuốc (tien_hoan_thuoc) — hôm nay chưa vào báo cáo, sổ nợ, chốt ca
--     nào (kế hoạch 3.2). Ròng theo tháng: dòng hoàn tác là số âm.
SELECT '(c) tien hoan thuoc' AS muc, c.code AS co_so,
       to_char(t.tao_luc AT TIME ZONE 'Asia/Ho_Chi_Minh', 'YYYY-MM') AS thang,
       count(*) FILTER (WHERE t.so_tien > 0) AS so_dong,
       count(*) FILTER (WHERE t.payment_bill_line_id IS NULL) AS khong_tim_thay_lan_thu,
       coalesce(sum(t.so_tien), 0) AS tong_rong
  FROM public.tien_hoan_thuoc t
  JOIN public.clinic c ON c.id = t.clinic_id
 GROUP BY 2, 3
 ORDER BY 2, 3;

-- (d) Phiếu hoàn còn CHỜ chi (PENDING) — số dư "chờ hoàn" sổ mới phải khớp.
SELECT '(d) hoan cho chi' AS muc, c.code AS co_so, r.method,
       count(*) AS so_phieu, coalesce(sum(r.amount), 0) AS tong,
       min(r.created_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date AS cu_nhat
  FROM public.payment_refund r
  JOIN public.clinic c ON c.id = r.clinic_id
 WHERE r.status = 'PENDING'
 GROUP BY 2, 3
 ORDER BY 2, 3;

-- (e) Phiếu hoàn CHI XONG SAU giờ huỷ lần thu (dữ liệu trước trigger 31/10/2026).
--     Dòng tiền mới ghi cả hai (tiền thật ra hai lần); báo cáo cũ trừ gộp nên che
--     mất một lần — số ở đây là chênh cũ/mới của chặng 1.
SELECT '(e) hoan sau huy' AS muc, c.code AS co_so,
       to_char(r.completed_at AT TIME ZONE 'Asia/Ho_Chi_Minh', 'YYYY-MM') AS thang,
       count(*) AS so_phieu, coalesce(sum(r.amount), 0) AS tong
  FROM public.payment_refund r
  JOIN public.payment_cycle pc
    ON pc.clinic_id = r.clinic_id AND pc.payment_cycle_id = r.payment_cycle_id
  JOIN public.clinic c ON c.id = r.clinic_id
 WHERE r.status = 'COMPLETED' AND pc.status = 'VOIDED'
   AND r.completed_at > pc.closed_at
 GROUP BY 2, 3
 ORDER BY 2, 3;
