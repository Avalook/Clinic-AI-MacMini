"""THỨ TỰ dòng đơn thuốc trên màn kê đơn: theo lần kê GỐC, không theo lần sửa.

Sửa dòng đã có nhà thuốc / thu ngân đụng tới là ĐÍNH CHÍNH (`dinh_chinh_don`):
dòng cũ đóng (`superseded_by_id` → dòng mới), dòng mới tạo lúc sửa. Xếp theo
`created_at` của dòng mới thì mỗi lần ô tự lưu, dòng vừa sửa nhảy xuống cuối —
bác sĩ đang gõ thấy cả đơn "tự tải lại" (Tuyền 03/12, staging). Khoá xếp = lúc tạo
của dòng TỔ TIÊN đầu tiên trong chuỗi đính chính (dòng chưa sửa: chính nó).

Dùng trong `ORDER BY` với bí danh bảng `p` (bảng `prescription`).
"""

THU_TU_GOC = """
    coalesce((
        WITH RECURSIVE truoc AS (
            SELECT o.id, o.created_at FROM public.prescription o
             WHERE o.clinic_id = p.clinic_id AND o.superseded_by_id = p.id
            UNION ALL
            SELECT o.id, o.created_at FROM public.prescription o
              JOIN truoc t ON o.superseded_by_id = t.id
             WHERE o.clinic_id = p.clinic_id)
        SELECT min(created_at) FROM truoc), p.created_at)
"""
