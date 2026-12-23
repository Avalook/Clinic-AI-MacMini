"""Luật bốn số dư + ghi chênh của sổ nghĩa vụ — phần thuần (chặng 3).

Ca DB (kịch bản thật theo ngày): ``test_tai_chinh_kb_*_db.py`` lớp ``nghia_vu``,
``test_so_nghia_vu_db.py``.
"""

from __future__ import annotations

from clinicai.services.tai_chinh.doc.nghia_vu import SoDu
from clinicai.services.tai_chinh.gia_tri import DongNguon
from clinicai.services.tai_chinh.nghia_vu import (
    Goi,
    so_du_goi,
    so_du_luot,
    so_du_nguon,
)
from clinicai.services.tai_chinh.so_nghia_vu import can_ghi_phan, loai_dong


def _d(**kw: object) -> DongNguon:
    co_ban: dict[str, object] = {
        "nguon_loai": "service_order",
        "nguon_id": "o1",
        "visit_id": "v1",
        "nhom": "DICH_VU",
        "ghi_nhan": False,
    }
    return DongNguon(**{**co_ban, **kw})  # type: ignore[arg-type]


def test_da_tra_chua_lam_la_nhan_truoc_lam_xong_thi_het() -> None:
    assert so_du_nguon(_d(da_thu=True, giu=500), 0) == SoDu(0, 500, 0, 0)
    assert so_du_nguon(_d(da_thu=True, giu=500, ghi_nhan=True), 500) == SoDu(0, 0, 0, 0)


def test_lam_xong_chua_tra_la_khach_no_tra_thua_vao_vi() -> None:
    assert so_du_nguon(_d(ghi_nhan=True), 800) == SoDu(0, 0, 0, 800)
    # khách trả lại 2 viên thuốc: giá trị 300, phòng khám vẫn giữ 500
    assert so_du_nguon(_d(ghi_nhan=True, da_thu=True, giu=500), 300) == SoDu(
        200, 0, 0, 0
    )


def test_bo_viec_da_tra_vao_vi_cho_hoan_tach_rieng() -> None:
    assert so_du_nguon(_d(bo=True, da_thu=True, giu=400), 0) == SoDu(400, 0, 0, 0)
    # lập phiếu hoàn chờ 400: tiền giữ về 0, chờ hoàn 400
    assert so_du_nguon(_d(bo=True, da_thu=True, cho_hoan=400), 0) == SoDu(0, 0, 400, 0)


def test_ck_chua_xac_minh_khong_thanh_vi() -> None:
    """Tiền chuyển khoản CHỜ xác minh chưa về tài khoản: không thành ví (khách không
    được trả bằng ví / hoàn tiền phòng khám chưa nhận) — cùng luật quầy
    ``dong_tien_thua``. Phần thừa chưa về nằm ở nhận trước (phép cân trừ CK chờ);
    xác minh xong (``cho_ck`` về 0) thì mới vào ví."""
    assert so_du_nguon(_d(bo=True, da_thu=True, giu=300, cho_ck=300), 0) == SoDu(
        0, 300, 0, 0
    )
    assert so_du_nguon(_d(bo=True, da_thu=True, giu=500, cho_ck=200), 0) == SoDu(
        300, 200, 0, 0
    )
    # Làm xong, trả 500 (200 đang chờ) cho giá trị 300: thừa 200 nhưng chỉ 300
    # đã về — chưa đồng nào vào ví.
    assert so_du_nguon(
        _d(ghi_nhan=True, da_thu=True, giu=500, cho_ck=200), 300
    ) == SoDu(0, 200, 0, 0)
    # Chưa làm, CK đang chờ: vẫn là nhận trước (như sổ công nợ — đã trả).
    assert so_du_nguon(_d(da_thu=True, giu=300, cho_ck=300), 0) == SoDu(0, 300, 0, 0)


def test_buoi_tra_truoc_tinh_o_goi_tien_giu_trong_goi_cung_vay() -> None:
    assert so_du_nguon(_d(goi_tra_truoc="lt1", ghi_nhan=True), 600) == SoDu(0, 0, 0, 0)
    # buổi trả trước mà thu lẻ riêng: phần lượt tính như thường
    assert so_du_nguon(_d(goi_tra_truoc="lt1", da_thu=True, giu=600), 0) == SoDu(
        0, 600, 0, 0
    )
    assert so_du_nguon(_d(giu_trong_goi=True, da_thu=True, giu=600), 0) == SoDu(
        0, 0, 0, 0
    )


def test_so_du_luot_cong_tung_nguon() -> None:
    ds = [(_d(ghi_nhan=True), 300), (_d(bo=True, da_thu=True, giu=100), 0)]
    assert so_du_luot(ds) == SoDu(100, 0, 0, 300)


def test_goi_dang_lam_la_nhan_truoc_dung_thi_thanh_vi() -> None:
    assert so_du_goi(Goi("lt1", 3000, 0, 1200, het=False)) == SoDu(0, 1800, 0, 0)
    assert so_du_goi(Goi("lt1", 3000, 0, 1200, het=True)) == SoDu(1800, 0, 0, 0)
    # làm vượt tiền trả trước (giá đổi / hoàn bớt): thiếu là khách nợ
    assert so_du_goi(Goi("lt1", 600, 0, 1200, het=False)) == SoDu(0, 0, 0, 600)
    # Gói dừng, tiền trả trước còn chờ xác minh CK: chưa về → không thành ví.
    assert so_du_goi(Goi("lt1", 3000, 0, 1200, het=True, cho_ck=3000)) == SoDu(
        0, 1800, 0, 0
    )
    assert so_du_goi(Goi("lt1", 3000, 0, 1200, het=True, cho_ck=1000)) == SoDu(
        800, 1000, 0, 0
    )


def test_can_ghi_chi_phan_doi_dau_ky_cho_phan_truoc_moc() -> None:
    k1, k2 = ("kh", "luot:a"), ("kh", "lieu_trinh:b")
    hien = {k1: SoDu(0, 500, 0, 0), k2: SoDu(0, 0, 0, 0)}
    cuoi = {k2: SoDu(0, 0, 0, 0)}
    (dong,) = can_ghi_phan(hien, cuoi, {k1: True}, "payment.service_collected")
    assert dong == ("kh", "luot:a", "DAU_KY", SoDu(0, 500, 0, 0), SoDu(0, 500, 0, 0))
    (dong,) = can_ghi_phan(
        {k1: SoDu(0, 0, 0, 0)},
        {k1: SoDu(0, 500, 0, 0)},
        {k1: True},
        "service.completed",
    )
    assert dong[2:4] == ("LAM_XONG", SoDu(0, -500, 0, 0))


def test_loai_dong_theo_su_kien() -> None:
    assert loai_dong("payment.refund_requested", dau_ky=False) == "HOAN"
    assert loai_dong("lieu_trinh.revised", dau_ky=False) == "LIEU_TRINH"
    assert loai_dong("visit.reopened", dau_ky=False) == "DOI_CHIEU"
    assert loai_dong(None, dau_ky=True) == "DAU_KY"
    # Phần "vi" đổi vì trả bằng ví / huỷ phiếu ví → DUNG_VI (3c); phần lượt vẫn THU.
    thu, huy = "payment.service_collected", "payment.collection_undone"
    assert loai_dong(thu, dau_ky=False, phan="vi") == "DUNG_VI"
    assert loai_dong(huy, dau_ky=False, phan="vi") == "DUNG_VI"
    assert loai_dong(thu, dau_ky=False, phan="luot:v") == "THU"
