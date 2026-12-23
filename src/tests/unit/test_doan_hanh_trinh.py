"""Tên từng đoạn trên thanh hành trình (Tuyền 23/12/2026) — hàm thuần, không DB.

Màn Hành trình in tên ngay trên từng đoạn, nên tên phải đi ĐÚNG đoạn của nó: các
bước giữa buổi xếp theo giờ thật, thứ tự mỗi khách một khác.
"""

from __future__ import annotations

from typing import Any

from clinicai.services.doan_hanh_trinh import TEN_NGAN, dong_gon_doan
from clinicai.services.hanh_trinh_khach_service import dung_hanh_trinh_khach
from tests.unit.test_hanh_trinh_khach import _buoi, _cd, p


def test_moi_doan_mot_ten_dung_thu_tu() -> None:
    g = _buoi()["gon"]
    assert g["doan_ten"] == [
        "Check-in",
        "Sinh hiệu",
        "Khám",
        "Tổng phân tích nước tiểu",
        "Siêu âm phụ khoa",
        "HPV PCR (40 type)",
        "Đọc kết quả",
        "Thuốc",
        "Check-out",
    ]
    assert len(g["doan_ten"]) == len(g["doan"]) == len(g["doan_ly_do"])


def test_ten_theo_gio_that_khong_theo_vi_tri() -> None:
    """Khách làm dịch vụ TRƯỚC khi bác sĩ khám: tên đi theo đoạn, không gắn cứng."""
    kq = dung_hanh_trinh_khach(
        luot={"visit_id": "v", "status": "IN_PROGRESS", "checked_in_at": p(0)},
        su_kien=[("consultation.started", p(40), {"loai": "PRIMARY"})],
        chi_dinh=[
            _cd(
                "cd",
                "Laser",
                "Phòng laser",
                xong=True,
                bat_dau=p(10),
                xong_luc=p(20),
                ex="COMPLETED",
            )
        ],
        hang=[],
        phien=[],
    )
    ten = kq["gon"]["doan_ten"]
    assert ten.index("Laser") < ten.index("Khám")


def test_ly_do_bam_don_chi_o_doan_co_co() -> None:
    buoc: list[dict[str, Any]] = [
        {"ma": "CHECK_IN", "ten": "Check-in", "trang_thai": "xong"},
        {
            "ma": "KHAM",
            "ten": "Khám bác sĩ chính",
            "trang_thai": "xong",
            "bam_don": True,
            "bam_don_ly_do": "không có giờ bắt đầu",
        },
    ]
    ra = dong_gon_doan(buoc)
    assert ra["doan_bam_don"] == [False, True]
    assert ra["doan_ly_do"] == [None, "không có giờ bắt đầu"]


def test_ca_bien_ten() -> None:
    # Rỗng → rỗng; bước lạ → tên đầy đủ của nó; dịch vụ thiếu tên → "Dịch vụ",
    # không để ô trống trên màn.
    assert dong_gon_doan([])["doan_ten"] == []
    ra = dong_gon_doan(
        [
            {"ma": "BUOC_MOI", "ten": "Bước mới", "trang_thai": "chua"},
            {
                "ma": "LAM_DV",
                "ten": "Làm dịch vụ",
                "trang_thai": "cho",
                "dich_vu": [{"ten": "", "trang_thai": "CHO_LAM"}],
            },
        ]
    )
    assert ra["doan_ten"] == ["Bước mới", "Dịch vụ"]
    assert ra["doan"] == ["chua", "cho"]


def test_ho_so_cu_giu_ten_bo_ly_do() -> None:
    """Hồ sơ Notion: giờ 00:00 giả nên không có "bấm dồn", tên vẫn đủ."""

    def gon(ho_so_cu: bool) -> dict[str, Any]:
        kq = dung_hanh_trinh_khach(
            luot={
                "visit_id": "v",
                "status": "COMPLETED",
                "checked_in_at": p(0),
                "closed_at": p(0),
                "ho_so_cu": ho_so_cu,
            },
            su_kien=[
                ("consultation.started", p(0), {"loai": "PRIMARY"}),
                ("consultation.completed", p(0), {"loai": "PRIMARY"}),
            ],
            chi_dinh=[],
            hang=[],
            phien=[],
        )
        g: dict[str, Any] = kq["gon"]
        return g

    # Cùng dữ liệu, lượt thường CÓ lý do — nếu không, test dưới luôn xanh.
    assert any(gon(False)["doan_ly_do"])
    g = gon(True)
    assert g["doan_ten"][0] == TEN_NGAN["CHECK_IN"]
    assert g["doan_ten"][-1] == TEN_NGAN["CHECK_OUT"]
    assert not any(g["doan_ly_do"]) and not any(g["doan_bam_don"])
