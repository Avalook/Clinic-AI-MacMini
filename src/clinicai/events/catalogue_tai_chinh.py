"""Phần danh mục sự kiện của khối tài chính (kế hoạch tài chính, chặng 2–3).

Tách khỏi `catalogue.py` vì tệp ấy đã quá trần kích thước (chỉ được giảm).
`catalogue.py` gọi `them_ben_nhan_tai_chinh` lúc dựng `DANH_MUC` và nạp lại các tên
ở đây, nên chỗ phát / bên nghe vẫn tra một danh mục duy nhất.

VÌ SAO GẮN THEO LUẬT, KHÔNG GHI TAY TỪNG MỤC. Sổ doanh thu đổi đúng khi giá trị của
một lượt đổi — cùng tập sự kiện mà sổ nợ (`SO_NO`) đã nghe. Ghi tay 22 chỗ thì lần
sau thêm sự kiện cho sổ nợ mà quên sổ doanh thu là lệch im lặng; một luật thì không.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from clinicai.events.khuon import PayloadSuKien, SuKien

#: SỔ DOANH THU (chặng 2): giá trị ghi nhận của từng nguồn đổi → ghi phần chênh
#: (`events/consumers/so_doanh_thu.py`).
SO_DOANH_THU = "so_doanh_thu"

#: Sổ nợ nghe mà doanh thu không đổi: ghi / huỷ ghi nợ chỉ đổi ai đang nợ.
_KHONG_NGHE = frozenset({"cong_no.ghi", "cong_no.huy"})
#: Đổi doanh thu mà sổ nợ không nghe: phiên khám xong / mở lại (phí khám, M1), buổi
#: liệu trình đổi gói, khách trả thuốc.
_NGHE_THEM = frozenset(
    {
        "consultation.completed",
        "consultation.reopened",
        "lieu_trinh.session_relinked",
        "medicine.returned_by_customer",
        "medicine.customer_return_undone",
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


SU_KIEN_TAI_CHINH: tuple[SuKien, ...] = (
    SuKien(
        ten="medicine.returned_by_customer",
        version=1,
        aggregate_type="phieu_kho",
        source_module="pharmacy",
        payload=KhachTraThuoc,
        nhan="Khách trả thuốc",
        is_public=False,
    ),
    SuKien(
        ten="medicine.customer_return_undone",
        version=1,
        aggregate_type="phieu_kho",
        source_module="pharmacy",
        payload=KhachTraThuoc,
        nhan="Hoàn tác phiếu khách trả thuốc",
        is_public=False,
    ),
)


def them_ben_nhan_tai_chinh(cac: Iterable[SuKien], so_no: str) -> list[SuKien]:
    """Gắn `SO_DOANH_THU` vào mọi sự kiện sổ nợ nghe (trừ `_KHONG_NGHE`) và
    `_NGHE_THEM`. Thuần; thứ tự bên nhận giữ nguyên, sổ doanh thu đứng sau."""
    ra = []
    for s in cac:
        nghe = (so_no in s.consumers and s.ten not in _KHONG_NGHE) or (
            s.ten in _NGHE_THEM
        )
        ra.append(replace(s, consumers=[*s.consumers, SO_DOANH_THU]) if nghe else s)
    return ra


__all__ = [
    "SO_DOANH_THU",
    "SU_KIEN_TAI_CHINH",
    "KhachTraThuoc",
    "them_ben_nhan_tai_chinh",
]
