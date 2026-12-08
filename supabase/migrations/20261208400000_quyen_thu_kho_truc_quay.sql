-- PHÂN QUYỀN KHO / QUẦY THUỐC (Tuyền chốt 08/12/2026).
--
-- Trước: mọi nút ghi ở Kho thuốc hỏi một quyền `pharmacy.dispense` — đã "mở full" cho mọi
-- nhân viên nội bộ, nên ai cũng nhập kho, sửa danh mục, kiểm đếm kho được.
-- Nay:
--   * KHO (thuốc trong kho, nhập, danh mục, kiểm đếm, sửa số lệch ở báo cáo kho): chỉ khối
--     `thu_kho` (quyền `pharmacy.kho.manage`). Mặc định Quản lý; cấp thêm ở màn Phân quyền.
--   * QUẦY (thuốc tại quầy, chuyển kho ↔ quầy, kiểm kê, khách trả thuốc): Thủ kho, hoặc
--     người xếp lịch đứng PHÒNG có khối `truc_quay_thuoc` — chỉ trong giờ ca của mình
--     (luật ở `src/clinicai/permissions/kho_quay.py`, không ở SQL).
--   * Bán / giao thuốc ở `/pharmacy` KHÔNG đổi (vẫn `pharmacy.dispense`).
--
-- Chạy lại được (ON CONFLICT / NOT EXISTS), không BEGIN/COMMIT.

INSERT INTO public.work_pack (ma, ten, module, mo_ta) VALUES
    ('thu_kho', 'Thủ kho', 'pharmacy',
     'Sửa kho thuốc (nhập, danh mục, kiểm đếm, sửa lô ở kho) và quầy mọi lúc'),
    ('truc_quay_thuoc', 'Trực quầy thuốc', 'pharmacy',
     'Người đứng phòng này sửa được quầy thuốc trong giờ ca của mình')
ON CONFLICT (ma) DO NOTHING;

INSERT INTO public.capability (ma, ten, work_pack, module, rui_ro, chung_chi_lam_sang) VALUES
    ('pharmacy.kho.manage', 'Sửa kho thuốc (thủ kho)', 'thu_kho', 'pharmacy',
     'operational', false),
    ('pharmacy.quay.manage', 'Sửa quầy thuốc trong ca trực', 'truc_quay_thuoc', 'pharmacy',
     'operational', false)
ON CONFLICT (ma) DO NOTHING;

-- Quản lý có mọi khối (catalogue.PRESET["MANAGEMENT"]; `test_danh_muc_quyen_db` so hai bên).
UPDATE public.quyen_preset p
   SET khoi = (SELECT array_agg(DISTINCT k ORDER BY k)
                 FROM unnest(p.khoi || ARRAY['thu_kho', 'truc_quay_thuoc']) AS k)
 WHERE p.he_thong
   AND p.ma = 'MANAGEMENT'
   AND NOT (p.khoi @> ARRAY['thu_kho', 'truc_quay_thuoc']);

-- "Quản lý, admin, sếp thì full" (Tuyền 08/12): ai đang giữ quyền Phân quyền (chỉ Quản
-- lý có) được cấp sẵn Thủ kho, để không người quản lý nào bị chặn lúc lên bản này.
INSERT INTO public.capability_grant
    (clinic_id, staff_id, capability, scope_type, scope_id, tu_khoi, tu_preset, ly_do)
SELECT DISTINCT g.clinic_id, g.staff_id, 'pharmacy.kho.manage', 'CLINIC', NULL::uuid,
       'thu_kho', g.tu_preset, 'Phân quyền kho / quầy thuốc (Tuyền 08/12/2026)'
  FROM public.capability_grant g
  JOIN public.staff s ON s.id = g.staff_id AND s.is_active
 WHERE g.capability = 'permission.manage'
   AND g.revoked_at IS NULL
   AND (g.valid_until IS NULL OR g.valid_until > now())
ON CONFLICT DO NOTHING;

-- Phòng quầy thuốc = phòng đang có chức năng "Xem nhà thuốc" (prod 08/12: "Quầy thuốc"
-- Kim Ngưu, "Thu ngân thuốc" Hào Nam). KHÔNG lấy theo "Nhà thuốc": Phòng CSKH cũng có
-- khối ấy để bán, mà người trực CSKH không phải người đứng quầy thuốc. Sai phòng thì
-- quản lý tick / bỏ tick ở Cấu trúc phòng khám.
INSERT INTO public.phong_chuc_nang (clinic_id, room_id, work_pack, theo_phong)
SELECT f.clinic_id, f.room_id, 'truc_quay_thuoc', false
  FROM public.phong_chuc_nang f
  JOIN public.clinic_room r ON r.id = f.room_id AND r.is_active
 WHERE f.work_pack = 'xem_nha_thuoc'
ON CONFLICT (room_id, work_pack) DO NOTHING;
