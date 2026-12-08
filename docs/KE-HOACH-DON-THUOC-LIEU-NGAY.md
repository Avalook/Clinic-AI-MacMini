# Kế hoạch: đơn thuốc theo liều × ngày, kê cả thuốc hết hàng, thu/in/huỷ ở quầy (03/12/2026)

Mức 3 (việc 2 có migration, chạm tiền/kho). Tuyền nêu yêu cầu 03/12; bản đồ điểm sửa do
agent `tim-cho-sua` lập cùng ngày. Nhánh mới từ `origin/main`, độc lập PR #685.

## Việc 1 — Bàn khám kê được thuốc hết hàng (Mức 2)

- Ô chọn thuốc ở bàn khám hiện MỌI thuốc danh mục đang dùng (bỏ lọc `con_hang`,
  `DonThuocPhieu.tsx:82`). Thuốc hết ở CẢ kho lẫn quầy: chữ cảnh báo "Hết ở cả kho và
  quầy" cạnh tên — cờ `het_ca_kho_quay` máy chủ tính bằng hàm đã có `het_hang.con_ban_duoc`
  (luật 1), gắn ở `thuoc/ke_don.py` (`gan_ton_ke_don`). Vật tư trùng mã: không cảnh báo.
- Gỡ chặn 422 khi LƯU đơn ở bàn khám / sửa đơn (`thuoc/ke_con_hang.ma_thuoc_dong` thôi gọi
  `chan_ke_het_hang`). Vẫn chặn tên lạ không có trong danh mục.
- Quầy vẫn chỉ bán thuốc có lô (giữ `chan_ke_dong_quay`, `ly_do_khoa_dong`).
- Thu ngân thuốc: dòng hết hàng **hiện bỏ tích** (tính ra: `checked = mua && !het_hang`,
  không UPDATE dữ liệu — luật 3/4). Nhân viên tích vào → báo "Thuốc đã hết hàng", không
  thu dòng đó; máy chủ `quay_thuoc_service.chon(mua=True)` cũng từ chối (409). Cần cờ máy
  chủ `het_hang` tách khỏi "Chỉ còn N" trong `hoa_don_thuoc.ly_do_khoa_cac_dong`.
- "Bán theo đơn này" ở Nhà thuốc: thuốc hết hàng **bỏ qua kèm lý do "đã hết hàng"** (vào
  `bo_qua` của `ban_theo_don.dong_can_them`) — hiện một thuốc hết làm hỏng cả lần nối đơn.
- Đường cũ → xử lý: luật 30/11 "kê đơn chỉ được thuốc có hàng" → gỡ ở bàn khám; test
  `test_7a_ke_thuoc_het_hang_422` đổi thành "lưu được"; `test_7e` (quầy chặn) giữ.

## Việc 2 — Liều dùng × số ngày = số lượng (Mức 3, migration)

- Bàn khám, mỗi dòng thuốc: **Liều dùng** (số thuốc uống trong 1 ngày) · **Số ngày** ·
  **Số lượng** (máy chủ tính = liều × số ngày, làm tròn lên, chỉ đọc) · ĐVT. Cách dùng
  (chữ) và Lưu ý giữ như cũ.
- Đơn vị: liều tính theo **đơn vị nhỏ nhất bán được** của thuốc (viên nếu thuốc có đơn vị
  con, không thì đơn vị kho). Số lượng ghi ra cùng đơn vị đó → thu ngân bán đúng số ấy.
- Migration mới `prescription`: `lieu_ngay numeric(10,3)` + `so_ngay int` (sự việc bác sĩ
  khai, CHECK > 0). Số lượng vẫn ghi vào `quantity`/`unit` như hiện nay (quầy, in, báo
  cáo đều đọc nó) — máy chủ tính lúc lưu, một hàm thuần trong `thuoc/cach_dung.py`
  (tái dùng `goi_y_so_luong`), gọi từ `cach_dung_db.chuan_hoa_dong`.
- Bác sĩ để trống liều/số ngày → như hôm nay: quầy nhập số lượng (không chặn lưu).
- Thuốc dùng ngoài da / gel / xịt: liều/ngày không hợp → để trống, ghi số lượng tay
  (ô Số lượng mở khi không có liều).
- **Đường cũ (PR E 26/11 — Tuyền: "hiểu sai đề bài") → xoá:** máy suy số ngày / ngày hết
  từ số lượng × cách dùng danh mục: cửa `POST /thuoc/cach-dung/tinh`, `GET /thuoc/het-thuoc`,
  `POST /thuoc/het-thuoc/dong`, `het_thuoc.py`, `tinh_don`, `useTinhCachDung.ts`, `KyKinh.tsx`,
  dòng "Đủ dùng … → hết …", chip "Dự kiến hết thuốc" ở quầy, ô "In ngày dự tính uống hết
  thuốc" trên hoá đơn + test tương ứng. **Giữ:** cột `cach_dung_ct`,
  `so_lieu_moi_don_vi_goc` (nền đơn vị con), cách dùng mặc định ở danh mục (điền sẵn chữ).

## Việc 3 — Thu ngay ở Cấp thuốc, In khi chưa thu, Huỷ đơn chờ thu (Mức 2)

- Khối thu `NhomThu` (dùng chung Thu ngân thuốc + Bán lẻ ở Nhà thuốc), cạnh "Tạo bill":
  - **In** — in đơn khi CHƯA thu, bản in ghi to "CHƯA THU TIỀN" (trang in mới
    `/print/don-thuoc-chua-thu?luot=`, theo mẫu phiếu hướng dẫn "CHƯA THANH TOÁN").
  - **Huỷ** — huỷ cả đơn chờ thu khi khách đổi ý: bắt lý do, hoàn tác được. Dùng lại đường
    đã có "Khách không mua đơn này" (`khach_khong_lay.khong_lay_ca_don` / `mo_lai_ca_don`),
    không viết đường thứ hai. Huỷ xong lượt rời danh sách "còn N khách chờ thu".
- Màn Cấp thuốc `/pharmacy`: lượt khám có đơn bác sĩ hiện thêm khối thu tiền thuốc (cùng
  `NhomThu`) cho người có lego "Thu tiền thuốc" → chọn đơn xong thu luôn, không sang Thu ngân.
- Vì sao hôm nay "không thu được" ở Cấp thuốc [đọc code, chưa bấm thử]: (a) lượt khám ở
  `/pharmacy` không có khối thu — chỉ lượt bán lẻ có; (b) tài khoản chỉ có quyền nhà thuốc
  mở được lượt bán lẻ nhưng thiếu lego "Thu tiền thuốc" → khối thu biến mất (việc dữ liệu:
  gán lego trên màn Phân quyền); (c) bán theo đơn cũ thiếu số lượng → giỏ 0đ (việc 2 gỡ).

## Chia PR

| PR | Gồm | Migration |
|---|---|---|
| 1 | Việc 1 + Việc 3 (cùng đụng quầy thu) | Không |
| 2 | Việc 2 + xoá đường cũ PR E | Có, 1 tệp |

Trần kích thước: `QuayThuNgan.tsx`, `ChinhDonQuay.tsx`, `InPhieuThu.tsx`, `dinh_chinh_don.py`,
`phieu_kham_service.py`, `quay_thuoc_service.py` đã ở trần → nút In/Huỷ, chip cảnh báo,
trang in là component/tệp MỚI; tệp cũ chỉ thêm một dòng gọi.

## Kịch bản bấm thử (người thật, staging)

1. Bàn khám: kê một thuốc đã hết cả kho/quầy → thấy "Hết ở cả kho và quầy", vẫn lưu được.
2. Kê thuốc còn hàng: Liều 2, Số ngày 10 → Số lượng 20 viên.
3. Thu ngân thuốc: dòng hết hàng không tích; tích vào → "Thuốc đã hết hàng"; dòng kia 20 viên.
4. Bấm In (chưa Tạo bill) → bản in "CHƯA THU TIỀN".
5. Bấm Huỷ → nhập lý do → lượt rời hàng chờ; Mở lại → quay về.
6. Nhà thuốc → Cấp thuốc: chọn lượt khám có đơn → thu ngay tại đó.
