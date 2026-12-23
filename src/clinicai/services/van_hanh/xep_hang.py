"""Một lịch hẹn / một lượt đến / một khách xét nghiệm nằm ở HÀNG nào của báo cáo. Thuần.

Mỗi mục được xếp vào các hàng một lần; con số trên màn và danh sách khách mở ra từ
con số ấy cùng đọc kết quả này, nên không thể lệch nhau.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Final

#: Nhóm mặt bệnh theo mẫu của phòng khám; mã loại khám ngoài bảng → "khac".
COT: Final[tuple[tuple[str, str], ...]] = (
    ("thai", "Thai"),
    ("noi_tiet", "Nội tiết, sàn chậu"),
    ("hiem_muon", "Hiếm muộn"),
    ("khac", "Khác"),
)
_NHOM: Final[dict[str, str]] = {
    "SAN_1": "thai",
    "SAN_2": "thai",
    "SAN_3": "thai",
    "HO_SO_SINH": "thai",
    "KHAM_TIEN_SAN": "thai",
    "NOI_TIET_TINH_DUC": "noi_tiet",
    "SAN_CHAU": "noi_tiet",
    "HIEM_MUON": "hiem_muon",
}

LICH_BO: Final = frozenset({"CANCELLED", "DOCTOR_DECLINED"})
#: Đã gọi nhưng chưa có câu trả lời của khách.
CHUA_BIET: Final = frozenset({"CHUA_NGHE_MAY", "KHONG_LIEN_LAC_DUOC", "HEN_GOI_LAI"})


@dataclass(frozen=True)
class Hang:
    ma: str
    nhan: str
    cap: int = 0
    giai_thich: str | None = None


TRUOC_CA: Final[tuple[Hang, ...]] = (
    Hang("bs_hen", "Lịch cũ, bác sĩ hẹn từ lần khám trước"),
    Hang("goi", "Đã gọi xác nhận", 1, "Lịch huỷ hoặc dời ngày tính là đã liên hệ"),
    Hang("goi_den", "Sẽ đến", 2),
    Hang("goi_chuyen", "Chuyển lịch sang ngày khác", 2),
    Hang("goi_bo", "Bỏ khám", 2),
    Hang("goi_chua_biet", "Chưa biết", 2, "Không nghe máy hoặc hẹn gọi lại"),
    Hang("chua_goi", "Chưa gọi xác nhận", 1),
    Hang("khach_cu", "Khách cũ tự đặt lịch"),
    Hang("khach_cu_bo", "Trong đó huỷ hoặc dời ngày", 1),
    Hang("moi", "Phát sinh mới, khách lần đầu"),
    Hang("moi_bo", "Trong đó huỷ hoặc dời ngày", 1),
    Hang("chot", "Chốt trước ca", 0, "Lịch còn hiệu lực trong ngày"),
)
TRONG_CA: Final[tuple[Hang, ...]] = (
    Hang("da_den", "Đã đến"),
    Hang("co_hen", "Có hẹn", 1),
    Hang("khong_hen", "Không hẹn", 1),
    Hang("dang_kham", "Đã đến, đang chờ hoặc đang khám"),
    Hang("kham_xong", "Đã khám xong"),
    Hang("ve_giua_chung", "Về giữa chừng"),
    Hang("chua_den", "Chưa đến", 0, "Lịch còn hiệu lực, khách chưa check-in"),
    Hang("khong_den", "Không đến"),
)
TRA_KET_QUA: Final[tuple[Hang, ...]] = (
    Hang("xn", "Khách có chỉ định xét nghiệm"),
    Hang("xn_lam", "Đã làm xét nghiệm", 1),
    Hang("xn_co", "Đã có đủ kết quả", 2),
    Hang("xn_da_tra", "Đã trả kết quả", 3),
    Hang("xn_chua_tra", "Chưa trả", 3),
    Hang("xn_hoi_bs", "Cần xin thêm ý kiến bác sĩ", 3),
    Hang("xn_chua_co", "Chưa có đủ kết quả", 2),
    Hang("xn_khong", "Không làm", 1),
)


def nhom_benh_cua(ma_loai: str | None) -> str:
    return _NHOM.get(ma_loai or "", "khac")


def hang_cua_lich(lich: Mapping[str, Any], hom_nay: date) -> frozenset[str]:
    """Các hàng chứa một lịch hẹn của ngày đang xem (kể cả lịch đã dời đi)."""
    chuyen = bool(lich["da_doi_ngay"])
    bo = not chuyen and lich["status"] in LICH_BO
    con = not chuyen and not bo
    ra: set[str] = set()
    if lich["bac_si_hen"]:
        ra |= {"bs_hen", *_hang_goi(lich["ket_qua_goi"], chuyen, bo)}
    else:
        nhom = "khach_cu" if lich["khach_cu"] else "moi"
        ra.add(nhom)
        if not con:
            ra.add(f"{nhom}_bo")
    if con:
        ra.add("chot")
        if not lich["da_den"]:
            het_ngay = lich["ngay"] < hom_nay or lich["status"] == "NO_SHOW"
            ra.add("khong_den" if het_ngay else "chua_den")
    return frozenset(ra)


def _hang_goi(ket_qua: str | None, chuyen: bool, bo: bool) -> set[str]:
    if chuyen:
        return {"goi", "goi_chuyen"}
    if bo or ket_qua == "TU_CHOI":
        return {"goi", "goi_bo"}
    if ket_qua is None:
        return {"chua_goi"}
    return {"goi", "goi_chua_biet" if ket_qua in CHUA_BIET else "goi_den"}


def hang_cua_luot(luot: Mapping[str, Any]) -> frozenset[str]:
    """Các hàng chứa một lượt đã check-in (lượt hoàn tác check-in đã loại ở câu đọc)."""
    if luot["kham_xong"]:
        buoc = "kham_xong"
    else:
        buoc = "ve_giua_chung" if luot["status"] == "INCOMPLETE" else "dang_kham"
    ra = {"da_den", buoc, "co_hen" if luot["co_hen"] else "khong_hen"}
    if luot.get("ca"):
        ra.add(f"ca_{luot['ca']}")
    return frozenset(ra)


def hang_cua_khach_xn(
    buoc: Sequence[int], *, da_bao: bool, hoi_bac_si: bool
) -> frozenset[str]:
    """Một khách có chỉ định xét nghiệm. ``buoc`` từng xét nghiệm: 0 chưa làm, 1 đã làm,
    2 có kết quả, 3 đã trả. ``da_bao`` = CSKH đã ghi báo kết quả cho khách."""
    lam = [b for b in buoc if b > 0]
    if not lam:
        return frozenset({"xn", "xn_khong"})
    if min(lam) < 2:
        return frozenset({"xn", "xn_lam", "xn_chua_co"})
    if min(lam) == 3 or da_bao:
        cuoi = "xn_da_tra"
    else:
        cuoi = "xn_hoi_bs" if hoi_bac_si else "xn_chua_tra"
    return frozenset({"xn", "xn_lam", "xn_co", cuoi})


def dem(
    hang: Sequence[Hang], muc: Iterable[tuple[frozenset[str], str]]
) -> list[dict[str, Any]]:
    """Bảng đếm: mỗi hàng × (tổng + từng nhóm mặt bệnh)."""
    ds = list(muc)
    ra = []
    for h in hang:
        cot = [c for hs, c in ds if h.ma in hs]
        so = {"tong": len(cot), **{ma: cot.count(ma) for ma, _ in COT}}
        ra.append(
            {
                "ma": h.ma,
                "nhan": h.nhan,
                "cap": h.cap,
                "giai_thich": h.giai_thich,
                "so": so,
            }
        )
    return ra


__all__ = [
    "COT",
    "TRA_KET_QUA",
    "TRONG_CA",
    "TRUOC_CA",
    "Hang",
    "nhom_benh_cua",
    "dem",
    "hang_cua_khach_xn",
    "hang_cua_lich",
    "hang_cua_luot",
]
