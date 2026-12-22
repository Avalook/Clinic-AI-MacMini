-- Xoá nợ ghi cả TỪNG DÒNG được xoá, để quầy / check-out không đòi lại đúng các dòng
-- ấy (M14). Tổng vẫn ở cột so_tien như cũ; dòng cũ không có chi tiết → '[]'.
--
-- Mỗi phần tử: {"nguon_loai": "service_order", "nguon_id": "…", "so_tien": 500000}.
-- Chạy lại được, không BEGIN/COMMIT.

ALTER TABLE public.xoa_no
    ADD COLUMN IF NOT EXISTS dong jsonb NOT NULL DEFAULT '[]'::jsonb
        CONSTRAINT xoa_no_dong_la_mang CHECK (jsonb_typeof(dong) = 'array');

COMMENT ON COLUMN public.xoa_no.dong IS
    'Nợ từng nguồn lúc xoá — quầy trừ đúng các dòng này (tai_chinh/chinh_hoa_don.py).';
