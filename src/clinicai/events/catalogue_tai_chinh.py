"""Phần danh mục sự kiện của khối tài chính (kế hoạch tài chính, chặng 2–3).

Tách khỏi `catalogue.py` vì tệp ấy đã quá trần kích thước (chỉ được giảm).
`catalogue.py` gọi `them_ben_nhan_tai_chinh` lúc dựng `DANH_MUC` và nạp lại các tên
ở đây, nên chỗ phát / bên nghe vẫn tra một danh mục duy nhất.

VÌ SAO GẮN THEO LUẬT, KHÔNG GHI TAY TỪNG MỤC. Hai sổ mới đổi đúng khi tiền hoặc việc
của một lượt đổi — cùng tập sự kiện mà sổ nợ (`SO_NO`) đã nghe. Ghi tay hơn hai chục
chỗ thì lần sau thêm sự kiện cho sổ nợ mà quên sổ mới là lệch im lặng; một luật thì
không.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from clinicai.events.khuon import PayloadSuKien, SuKien

#: SỔ DOANH THU (chặng 2): giá trị ghi nhận của từng nguồn đổi → ghi phần chênh
#: (`events/consumers/so_doanh_thu.py`).
SO_DOANH_THU = "so_doanh_thu"
#: SỔ NGHĨA VỤ (chặng 3): ví, nhận trước, chờ hoàn, khách nợ của khách đổi → ghi
#: phần chênh (`events/consumers/so_nghia_vu.py`).
SO_NGHIA_VU = "so_nghia_vu"

#: Sổ nợ nghe mà hai sổ mới không đổi: ghi / huỷ ghi nợ chỉ đổi ai đang theo dõi nợ.
_KHONG_NGHE = frozenset({"cong_no.ghi", "cong_no.huy"})
#: Đổi doanh thu mà sổ nợ không nghe: phiên khám xong / mở lại (phí khám, M1), buổi
#: liệu trình đổi gói, khách trả thuốc. Đổi doanh thu thì đổi cả nghĩa vụ.
_DOANH_THU_THEM = frozenset(
    {
        "consultation.completed",
        "consultation.reopened",
        "lieu_trinh.session_relinked",
        "medicine.returned_by_customer",
        "medicine.customer_return_undone",
    }
)
#: Chỉ đổi nghĩa vụ: phiếu hoàn lập / đóng (chờ hoàn), liệu trình trả trước / dừng,
#: quản lý xoá / khôi phục nợ.
_NGHIA_VU_THEM = frozenset(
    {
        "payment.refund_requested",
        "payment.refund_closed",
        "lieu_trinh.revised",
        "lieu_trinh.prepay_set",
        "debt.written_off",
        "debt.write_off_undone",
    }
)


class KhachTraThuoc(PayloadSuKien):
    """`medicine.returned_by_customer` / `medicine.customer_return_undone` — phiếu
    khách trả thuốc ở Kho → Nhập thuốc (03/12) và lệnh hoàn tác phiếu ấy. `so_tien`
    là tổng tiền thuốc trả (0 ở hoàn tác — bên nghe tính lại từ sổ)."""

    phieu_kho_id: str
    clinic_patient_id: str
    visit_ids: list[str]
    so_tien: int


class DaHoanTien(PayloadSuKien):
    """Một phiếu hoàn tiền: `payment.refunded` (đã chi), `payment.refund_requested`
    (lập, đang chờ chi), `payment.refund_closed` (chờ rồi không chi: thất bại / huỷ)."""

    visit_id: str
    refund_id: str
    so_tien: int


class ChuyenKhoanCho(PayloadSuKien):
    """`payment.transfer_pending` — lần thu chuyển khoản đang chờ xác minh
    (`tai_chinh/ghi/su_kien_ck_cho.py`). ``kind``: dich_vu / thuoc / vat_tu."""

    visit_id: str
    payment_cycle_id: str
    kind: str
    so_tien: int


class XoaNo(PayloadSuKien):
    """`debt.written_off` / `debt.write_off_undone` — quản lý xoá nợ của một lượt
    và lệnh bù khôi phục (M14). ``so_tien``: nợ của lượt lúc bấm xoá."""

    xoa_no_id: str
    visit_id: str
    clinic_patient_id: str
    so_tien: int


class HenLamDotSau(PayloadSuKien):
    """`service_order.deferred` / `service_order.deferral_undone` — dịch vụ đã thu,
    khách về chưa làm, quầy ghi "làm đợt sau" / bỏ hẹn (Q4, 22/12/2026). Không đổi
    tiền, không đổi chỉ định → không sổ nào nghe."""

    hen_id: str
    order_id: str
    visit_id: str


def _hen(ten: str, nhan: str) -> SuKien:
    return SuKien(
        ten=ten,
        version=1,
        aggregate_type="hen_lam_dot_sau",
        source_module="xu_ly_no_vi",
        payload=HenLamDotSau,
        nhan=nhan,
        is_public=False,
    )


def _xoa_no(ten: str, nhan: str) -> SuKien:
    return SuKien(
        ten=ten,
        version=1,
        aggregate_type="xoa_no",
        source_module="xu_ly_no_vi",
        payload=XoaNo,
        nhan=nhan,
        is_public=False,
    )


def _hoan(ten: str, nhan: str) -> SuKien:
    return SuKien(
        ten=ten,
        version=1,
        aggregate_type="payment_refund",
        source_module="payment",
        payload=DaHoanTien,
        nhan=nhan,
        is_public=False,
    )


def _tra_thuoc(ten: str, nhan: str) -> SuKien:
    return SuKien(
        ten=ten,
        version=1,
        aggregate_type="phieu_kho",
        source_module="pharmacy",
        payload=KhachTraThuoc,
        nhan=nhan,
        is_public=False,
    )


SU_KIEN_TAI_CHINH: tuple[SuKien, ...] = (
    _tra_thuoc("medicine.returned_by_customer", "Khách trả thuốc"),
    _tra_thuoc("medicine.customer_return_undone", "Hoàn tác phiếu khách trả thuốc"),
    _hoan("payment.refund_requested", "Lập phiếu hoàn, chờ chi"),
    _hoan("payment.refund_closed", "Phiếu hoàn chờ đã đóng, không chi"),
    # Sổ nợ nghe (khách về rồi mới trả CK); hai sổ mới tự nghe theo luật "như SO_NO".
    SuKien(
        ten="payment.transfer_pending",
        version=1,
        aggregate_type="payment_cycle",
        source_module="payment",
        payload=ChuyenKhoanCho,
        nhan="Thu chuyển khoản, chờ xác minh",
        consumers=["so_no"],
        is_public=False,
    ),
    _xoa_no("debt.written_off", "Quản lý xoá nợ"),
    _xoa_no("debt.write_off_undone", "Khôi phục nợ đã xoá"),
    _hen("service_order.deferred", "Hẹn khách làm dịch vụ đợt sau"),
    _hen("service_order.deferral_undone", "Bỏ hẹn làm đợt sau"),
)


def them_ben_nhan_tai_chinh(cac: Iterable[SuKien], so_no: str) -> list[SuKien]:
    """Gắn bên nhận hai sổ tài chính. Thuần; thứ tự bên nhận cũ giữ nguyên.

    Sổ doanh thu: mọi sự kiện sổ nợ nghe (trừ ``_KHONG_NGHE``) + ``_DOANH_THU_THEM``.
    Sổ nghĩa vụ: mọi sự kiện sổ doanh thu nghe + ``_NGHIA_VU_THEM``."""
    ra = []
    for s in cac:
        dt = (so_no in s.consumers and s.ten not in _KHONG_NGHE) or (
            s.ten in _DOANH_THU_THEM
        )
        nv = dt or s.ten in _NGHIA_VU_THEM
        them = [SO_DOANH_THU] * dt + [SO_NGHIA_VU] * nv
        ra.append(replace(s, consumers=[*s.consumers, *them]) if them else s)
    return ra


__all__ = [
    "SO_DOANH_THU",
    "SO_NGHIA_VU",
    "SU_KIEN_TAI_CHINH",
    "DaHoanTien",
    "HenLamDotSau",
    "KhachTraThuoc",
    "XoaNo",
    "them_ben_nhan_tai_chinh",
]
