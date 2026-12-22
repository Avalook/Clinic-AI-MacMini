-- Chụp số của khách LÚC PHÁT sự kiện, cho sổ doanh thu và sổ nghĩa vụ (lỗi T2).
--
-- Hai sổ do worker ghi sau cú bấm: worker đọc số HIỆN TẠI rồi ghi phần chênh ở giờ
-- của sự kiện. Worker trễ, hoặc một việc bị kẹt, thì số hiện tại đã gồm cả việc xảy
-- ra SAU: doanh thu ngày sau rơi vào ngày trước (hoặc ngược lại). Bản chụp giữ số
-- đúng lúc bấm; worker chỉ dùng nó khi đã có việc sau (events/chup_so.py).
--
-- Đặt ở dòng giao (mỗi sự kiện × bên nhận một dòng, đúng khoá của bản chụp) để khỏi
-- thêm bảng; ghi sổ xong thì xoá nội dung chụp. `clinic_patient_id` cùng tên cột ở
-- các bảng khác nên `don_khach_thu` tự thấy.
ALTER TABLE public.event_delivery
    ADD COLUMN IF NOT EXISTS clinic_patient_id uuid,
    ADD COLUMN IF NOT EXISTS chup              jsonb,
    ADD COLUMN IF NOT EXISTS chup_xong_luc     timestamptz;

COMMENT ON COLUMN public.event_delivery.chup IS
    'Số của khách lúc phát sự kiện, chờ vào sổ; NULL khi đã ghi hoặc bên nhận không cần.';
COMMENT ON COLUMN public.event_delivery.chup_xong_luc IS
    'Lúc việc này đã vào sổ — kể cả khi việc SAU của cùng khách ghi bù cho nó.';

-- Bản chụp chưa vào sổ của một khách: luôn rất ít dòng.
CREATE INDEX IF NOT EXISTS ix_event_delivery_chup_cho
    ON public.event_delivery (clinic_id, clinic_patient_id, consumer)
    WHERE chup IS NOT NULL;
