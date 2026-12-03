"""THỨ TỰ dòng đơn thuốc trên màn kê đơn: theo dòng kê GỐC, không theo lần sửa.

Sửa dòng đã có nhà thuốc / thu ngân đụng tới là ĐÍNH CHÍNH (`dinh_chinh_don`):
dòng cũ đóng (`superseded_by_id` → dòng mới), dòng mới tạo lúc sửa, MÃ mới. Xếp theo
`created_at, id` của dòng mới thì mỗi lần ô tự lưu, dòng vừa sửa nhảy chỗ — bác sĩ
đang gõ thấy cả đơn "tự tải lại" (Tuyền 03/12, staging). Khoá xếp = (lúc tạo, mã)
của dòng TỔ TIÊN đầu chuỗi đính chính (dòng chưa sửa: chính nó). Phải giữ cả MÃ gốc:
các dòng lưu cùng một lần có cùng `created_at`, chỉ mã phân thứ tự giữa chúng.

Dùng trong `ORDER BY` với bí danh bảng `p` (bảng `prescription`).
"""

THU_TU_GOC = """
    -- rx:gom-ca-lich-su: lần ngược các dòng đã đính chính để lấy dòng kê gốc
    coalesce((
        WITH RECURSIVE truoc AS (
            SELECT o.id, o.created_at, 1 AS sau FROM public.prescription o
             WHERE o.clinic_id = p.clinic_id AND o.superseded_by_id = p.id
            UNION ALL
            SELECT o.id, o.created_at, t.sau + 1 FROM public.prescription o
              JOIN truoc t ON o.superseded_by_id = t.id
             WHERE o.clinic_id = p.clinic_id)
        SELECT ROW(created_at, id) FROM truoc ORDER BY sau DESC LIMIT 1),
        ROW(p.created_at, p.id))
"""
