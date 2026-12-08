"""Khách trả thuốc ở QUẦY → tab Khách trả thuốc (Tuyền duyệt 03/12/2026, chuyển 08/12;
docs/KE-HOACH-KHACH-TRA-THUOC.md).

Một lần khách trả = một phiếu kho loại HOAN (`HT-<cơ sở>-0001`). Thuốc về ĐÚNG lô đã
giao, bán lại được ngay; tiền trả lại ghi vào sổ riêng `tien_hoan_thuoc`, chưa trừ quỹ
nào. Hoàn tác = phiếu HOAN ngược (`hoan_tac_cua`), ghi bù — không sửa bản cũ.

- `doc`: tìm đơn đã giao của khách, danh sách phiếu hoàn, dữ liệu phiếu in.
- `ghi`: xem trước tiền, ghi phiếu, hoàn tác.
- `luat`: hàm thuần (khuôn lý do, đọc số).
"""
