"""Bản khai module "Sổ doanh thu" (kế hoạch tài chính chặng 2, 21/12/2026).

Tách khỏi `modules.py` vì tệp ấy đã quá trần kích thước (chỉ được giảm); `modules.py`
chỉ giữ một dòng gọi. Mẫu: `modules_van_hanh.py`. Chặng 3 thêm sổ nghĩa vụ vào đây.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from clinicai.modules import Module


def khai_module_so_doanh_thu() -> Module:
    """Một chỗ ghi doanh thu: giá trị ghi nhận của từng nguồn đổi → dòng chênh.

    Chỉ ĐỌC luật của các khối khác (làm xong, khám xong, tiền thu, hoàn, khách trả
    thuốc); không có lệnh của riêng mình."""
    from clinicai.modules import Module

    return Module(
        ma="so_doanh_thu",
        ten="Sổ doanh thu (giá trị ghi nhận theo nguồn)",
        nghe=[
            # Làm xong / không làm / bỏ / khôi phục / mang sang chỉ định
            "service.started",
            "service.completed",
            "service.not_performed",
            "service.start_cancelled",
            "service.completion_undone",
            "service_order.cancelled",
            "service_order.restored",
            "service_order.carried_over",
            # Phí khám (M1) — phiên khám hoàn tất / mở lại; dịch vụ khám đã chọn
            "consultation.completed",
            "consultation.reopened",
            "visit.exam_service_changed",
            "visit.supply_changed",
            "visit.checked_out",
            "visit.left_early",
            "visit.reopened",
            # Tiền: thu (cả CK chờ xác minh), huỷ, hoàn; thuốc giao / đính chính / trả
            "payment.service_collected",
            "payment.medicine_collected",
            "payment.transfer_pending",
            "payment.collection_undone",
            "payment.refunded",
            "medicine.dispensed",
            "medicine.dispense_undone",
            "prescription.saved",
            "lieu_trinh.session_relinked",
            "medicine.returned_by_customer",
            "medicine.customer_return_undone",
        ],
        ben_nhan=["so_doanh_thu"],
        bang=["so_doanh_thu", "tai_chinh_moc"],
    )


def khai_module_so_nghia_vu() -> Module:
    """Một chỗ ghi ví / nhận trước / chờ hoàn / khách nợ: số dư từng phần của khách
    đổi → dòng chênh. Nghe mọi thứ sổ doanh thu nghe (tiền đổi thì nghĩa vụ đổi) +
    phiếu hoàn lập / đóng + liệu trình trả trước / dừng."""
    from clinicai.modules import Module

    dt = khai_module_so_doanh_thu()
    return Module(
        ma="so_nghia_vu",
        ten="Sổ nghĩa vụ (ví, nhận trước, chờ hoàn, khách nợ)",
        nghe=[
            *dt.nghe,
            "payment.refund_requested",
            "payment.refund_closed",
            "lieu_trinh.revised",
            "lieu_trinh.prepay_set",
            "debt.written_off",
            "debt.write_off_undone",
        ],
        ben_nhan=["so_nghia_vu"],
        bang=["so_nghia_vu"],
    )


def khai_module_xu_ly_no_vi() -> Module:
    """Quản lý xử lý nợ / ví (M14): xoá nợ, khôi phục, số ngày nhắc; dịch vụ đã về
    còn chờ — hẹn làm đợt sau (Q4). Ghi sự việc; số dư do sổ nghĩa vụ tính."""
    from clinicai.modules import Module

    return Module(
        ma="xu_ly_no_vi",
        ten="Nợ và ví khách (quản lý xử lý)",
        lenh=[
            "XoaNo",
            "KhoiPhucNo",
            "DatSoNgayNhacNo",
            "HenLamDotSau",
            "BoHenLamDotSau",
        ],
        phat=[
            "debt.written_off",
            "debt.write_off_undone",
            "service_order.deferred",
            "service_order.deferral_undone",
        ],
        bang=["xoa_no", "nhac_no_cai_dat", "hen_lam_dot_sau"],
        quyen=["accounting.debt.manage", "payment.service.collect"],
    )


def khai_module_tien_quay() -> Module:
    """Thu ngân đối chiếu ca: bảng tiền của mình và tiền lẻ đầu ca. Chỉ đọc sổ thu;
    tiền lẻ là khoản cấp để thối, không phải tiền thu nên không phát sự kiện tiền."""
    from clinicai.modules import Module

    return Module(
        ma="tien_quay",
        ten="Đối chiếu tiền ở quầy (tiền lẻ đầu ca)",
        lenh=["GhiTienLeDauCa"],
        bang=["tien_le_dau_ca"],
        quyen=["payment.service.collect"],
    )


def khai_module_tai_chinh() -> list[Module]:
    """Mọi module của khối tài chính — `modules.py` gọi một lần."""
    return [
        khai_module_so_doanh_thu(),
        khai_module_so_nghia_vu(),
        khai_module_xu_ly_no_vi(),
        khai_module_tien_quay(),
    ]


__all__ = [
    "khai_module_tien_quay",
    "khai_module_so_doanh_thu",
    "khai_module_so_nghia_vu",
    "khai_module_tai_chinh",
    "khai_module_xu_ly_no_vi",
]
