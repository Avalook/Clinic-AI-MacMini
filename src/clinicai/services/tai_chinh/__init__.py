"""Khối tài chính — một luật cho dòng tiền, doanh thu, bốn số dư của khách.

Kế hoạch: ``docs/KE-HOACH-TAI-CHINH.md``. Chặng 0 chỉ có HỢP ĐỒNG ĐỌC (``doc/``):
chữ ký ba câu hỏi mà chín kịch bản KB1–KB9 kiểm
(``tests/services/test_tai_chinh_kb_*_db.py``). Mỗi hàm báo ``NotImplementedError``
kèm chặng sẽ làm; chặng nào làm xong thì test của lớp đó tự hết ``xfail``.

Phương trình cân (mục 0 kế hoạch), cho một khách trong một khoảng ``[tu, den)``:

    thuc_thu_rong = doanh_thu_thuan − no_da_xoa
                    + Δ(vi + nhan_truoc + cho_hoan) − Δ(khach_no)

Khoảng là ``timestamptz`` nửa mở. Đổi ngày lịch sang khoảng là việc của cửa API
(giờ Việt Nam), không phải của lớp đọc.
"""
