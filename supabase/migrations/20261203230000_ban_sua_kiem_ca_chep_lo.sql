-- Bản sửa phiếu kiểm ca ĐANG NHÁP mà chưa có lô: chép số từng lô của phiếu gốc.
--
-- Từ 03/12 (services/kiem_ca_ban_sua.py) bản sửa chép cả lô lúc tạo. Bản sửa tạo
-- trước đó chỉ có tổng theo thuốc → màn mất lô / hạn, chốt không được. Prod 03/12
-- 17:00: đúng 1 phiếu như vậy (Ca chiều · Đầu ca, 54 dòng, 0 lô; gốc 59 lô).
--
-- Chỉ chép cho dòng thuốc mà bản sửa còn ĐÚNG tổng của phiếu gốc (chưa ai sửa) —
-- tổng dòng = cộng các lô nên trigger cuối giao dịch vẫn đúng. Dòng đã sửa tổng thì
-- giữ theo thuốc (bản sửa vẫn chốt được theo thuốc như trước).
-- Không đụng phiếu đã chốt.
-- Diễn tập: chạy lại không đổi gì (NOT EXISTS lô của bản sửa + ON CONFLICT).
-- Rollback ứng dụng: dữ liệu lô của bản sửa vẫn hợp lệ với bản cũ (bản cũ chỉ đọc).

INSERT INTO public.kiem_ke_ca_dong_lo (clinic_id, kiem_ke_ca_id, drug_catalog_id,
                                       don_vi, drug_batch_id, dem, dem_luc)
SELECT l.clinic_id, s.id, l.drug_catalog_id, l.don_vi, l.drug_batch_id, l.dem,
       l.dem_luc
  FROM public.kiem_ke_ca s
  JOIN public.kiem_ke_ca_dong_lo l ON l.kiem_ke_ca_id = s.phieu_truoc_id
  JOIN public.kiem_ke_ca_dong ds ON ds.kiem_ke_ca_id = s.id
       AND ds.drug_catalog_id = l.drug_catalog_id AND ds.don_vi = l.don_vi
  JOIN public.kiem_ke_ca_dong dg ON dg.kiem_ke_ca_id = s.phieu_truoc_id
       AND dg.drug_catalog_id = l.drug_catalog_id AND dg.don_vi = l.don_vi
       AND dg.dem = ds.dem
 WHERE s.phieu_truoc_id IS NOT NULL
   AND s.trang_thai = 'NHAP'
   AND NOT EXISTS (SELECT 1 FROM public.kiem_ke_ca_dong_lo x
                    WHERE x.kiem_ke_ca_id = s.id)
ON CONFLICT (kiem_ke_ca_id, drug_batch_id) DO NOTHING;
