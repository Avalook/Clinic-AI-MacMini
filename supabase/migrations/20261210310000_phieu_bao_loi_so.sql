-- SỐ THỨ TỰ PHIẾU BÁO LỖI (Tuyền 10/12/2026).
--
-- Tiêu đề trang Notion: "Báo lỗi số 001 ngày 06/12/26 lúc 00:20". Số tăng dần mãi
-- trên toàn hệ thống, theo giờ gửi; phiếu đầu tiên còn lại (Pk kết thúc làm việc
-- lúc 23:59…) là số 1.
--
-- Vì sao LƯU số chứ không đếm (row_number) mỗi lần đọc: đếm thì xoá một phiếu là
-- mọi phiếu sau đổi số, tiêu đề Notion nhảy theo. Số đã cấp là sự việc, không đổi.
-- Sequence có thể nhảy số khi một lượt gửi bị huỷ giữa chừng — chấp nhận.

CREATE SEQUENCE IF NOT EXISTS public.phieu_bao_loi_so_seq AS bigint;

ALTER TABLE public.phieu_bao_loi ADD COLUMN IF NOT EXISTS so bigint;

-- Điền sẵn cho phiếu đã có, theo giờ gửi (cùng giờ thì theo id cho ổn định).
UPDATE public.phieu_bao_loi p
   SET so = d.so
  FROM (SELECT id, row_number() OVER (ORDER BY gui_luc, id) AS so
          FROM public.phieu_bao_loi) d
 WHERE d.id = p.id AND p.so IS NULL;

SELECT setval('public.phieu_bao_loi_so_seq',
              coalesce((SELECT max(so) FROM public.phieu_bao_loi), 0) + 1, false);

ALTER SEQUENCE public.phieu_bao_loi_so_seq OWNED BY public.phieu_bao_loi.so;
ALTER TABLE public.phieu_bao_loi
    ALTER COLUMN so SET DEFAULT nextval('public.phieu_bao_loi_so_seq'),
    ALTER COLUMN so SET NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS phieu_bao_loi_so_key ON public.phieu_bao_loi (so);

REVOKE ALL ON SEQUENCE public.phieu_bao_loi_so_seq FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SEQUENCE public.phieu_bao_loi_so_seq TO service_role;

COMMENT ON COLUMN public.phieu_bao_loi.so IS
'Số thứ tự phiếu, tăng dần toàn hệ thống, cấp lúc gửi, không đổi. Tiêu đề Notion "Báo lỗi số 001…".';
