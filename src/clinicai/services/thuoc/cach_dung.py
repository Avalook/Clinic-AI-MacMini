"""Cách dùng có cấu trúc (câu in trên đơn) + số lượng theo liều × số ngày. Hàm thuần.

- `CachDung` / `cau_cach_dung`: mặc định ở danh mục (Kho thuốc › Danh mục) và bản chụp
  trên dòng đơn (`cach_dung_ct`) — câu in do MÁY sinh từ cấu trúc.
- Liều × số ngày (Tuyền 03/12, `docs/KE-HOACH-DON-THUOC-LIEU-NGAY.md` việc 2): bác sĩ
  khai liều 1 ngày + số ngày, máy chủ tính số lượng lúc lưu — làm tròn LÊN. Ô rác
  (chữ, âm, 0, quá trần) đọc ra None, không ném; báo lỗi là việc của nơi gọi.

Luật Tuyền chốt cho cấu trúc danh mục: danh mục lưu KHOẢNG ("1–2 lần") thì bác sĩ phải
chọn một số — chưa chọn thì không sinh câu thiếu (không lấy cận dưới/trên thay bác sĩ).
"""

from __future__ import annotations

import math
import re
from decimal import Decimal
from fractions import Fraction
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

Kieu = Literal["ngay", "tuan", "thang", "cach_ngay", "chu_ky", "chu"]
#: Số ngày của một chu kỳ dùng: "tháng" tính 30 ngày (Tuyền 26/11: ngày / tuần / tháng).
NGAY_MOI_KY = {"ngay": 1, "tuan": 7, "thang": 30}
#: Trần ô liều 1 ngày / số ngày một đơn — quá trần là gõ nhầm ("200" ngày), hỏi lại.
LIEU_NGAY_TOI_DA = Decimal(100)
SO_NGAY_TOI_DA = 365

LY_DO_NGOAI_DANH_MUC = "Thuốc ngoài danh mục — chỉ ghi chữ, không tính ngày."


class CachDung(BaseModel):
    """Một cách dùng: mặc định ở danh mục, bản chụp trên dòng đơn (`cach_dung_ct`)."""

    model_config = ConfigDict(extra="ignore")

    kieu: Kieu = "chu"
    #: Mỗi lần bao nhiêu (cho số lẻ 0,5). None = chưa chọn (khi có khoảng).
    moi_lan: Decimal | None = Field(default=None, gt=0, le=100)
    khoang_lan: tuple[Decimal, Decimal] | None = None
    #: Số lần mỗi ngày (kiểu ngày / chu kỳ) hoặc mỗi tuần (kiểu tuần).
    so_lan: int | None = Field(default=None, ge=1, le=24)
    khoang_so_lan: tuple[int, int] | None = None
    #: Chu kỳ kinh: từ ngày X đến ngày Y.
    tu_ngay: int | None = Field(default=None, ge=1, le=60)
    den_ngay: int | None = Field(default=None, ge=1, le=60)
    #: Kiểu "cach_ngay": N ngày dùng 1 lần ("cách ngày" = 2, "3 ngày 1 lần" = 3).
    moi_n_ngay: int | None = Field(default=None, ge=2, le=90)
    #: "trong N ngày" (tuỳ chọn) — chỉ để in trong câu.
    trong_ngay: int | None = Field(default=None, ge=1, le=366)
    don_vi_lieu: str = Field(default="viên", min_length=1, max_length=20)
    #: Phần chữ thêm vào câu: thời điểm, lưu ý ngắn ("sau ăn tối").
    thoi_diem: str = Field(default="", max_length=300)

    @model_validator(mode="after")
    def _trong_khoang(self) -> CachDung:
        for gt, kh, ten in (
            (self.moi_lan, self.khoang_lan, "Mỗi lần"),
            (self.so_lan, self.khoang_so_lan, "Số lần"),
        ):
            if kh is None:
                continue
            if kh[0] <= 0 or kh[0] > kh[1]:
                raise ValueError(f"{ten}: khoảng không hợp lệ.")
            if gt is not None and not kh[0] <= gt <= kh[1]:
                khoang = f"{_so_lieu_chu(kh[0])}–{_so_lieu_chu(kh[1])}"
                raise ValueError(f"{ten} phải chọn trong khoảng {khoang}.")
        return self


def doc_ct(v: Any) -> CachDung | None:
    """jsonb đã lưu → CachDung; hỏng/rỗng thì None (không ném — dữ liệu cũ, tay sửa)."""
    if v is None or v == "":
        return None
    try:
        if isinstance(v, str):
            return CachDung.model_validate_json(v)
        return CachDung.model_validate(v)
    except (ValidationError, ValueError):
        return None


def _so_lieu_chu(x: Decimal | Fraction | int | float) -> str:
    """1 → "1", 0.5 → "0,5", 1.25 → "1,25" (kiểu Việt)."""
    d = (
        Decimal(x.numerator) / Decimal(x.denominator)
        if isinstance(x, Fraction)
        else Decimal(x)
    )
    s = format(d.quantize(Decimal("0.01")).normalize(), "f")
    return s.replace(".", ",")


def _chon(gt: Any, kh: Any) -> str:
    if gt is not None:
        return _so_lieu_chu(gt)
    return f"{_so_lieu_chu(kh[0])}–{_so_lieu_chu(kh[1])}" if kh else "?"


def chua_chon_khoang(ct: CachDung) -> bool:
    return (ct.khoang_lan is not None and ct.moi_lan is None) or (
        ct.khoang_so_lan is not None and ct.so_lan is None and ct.kieu != "cach_ngay"
    )


def cau_cach_dung(ct: CachDung | None, chu_cu: str = "") -> str:
    """Câu in trên đơn. Kiểu "chu" giữ nguyên chữ bác sĩ/danh mục."""
    if ct is None or ct.kieu == "chu":
        return chu_cu.strip()
    lan = _chon(ct.so_lan, ct.khoang_so_lan)
    moi = f"mỗi lần {_chon(ct.moi_lan, ct.khoang_lan)} {ct.don_vi_lieu}"
    n = ct.moi_n_ngay or 2
    dau = {
        "ngay": f"Ngày {lan} lần",
        "tuan": f"Tuần {lan} lần",
        "thang": f"Tháng {lan} lần",
        "cach_ngay": "Cách ngày 1 lần" if n == 2 else f"{n} ngày 1 lần",
        "chu_ky": f"Ngày {lan} lần, từ ngày {ct.tu_ngay or '?'} đến ngày "
        f"{ct.den_ngay or '?'} chu kỳ kinh",
    }[ct.kieu]
    cau = f"{dau}, {moi}"
    if ct.trong_ngay and ct.kieu != "chu_ky":
        cau += f", trong {ct.trong_ngay} ngày"
    them = ct.thoi_diem.strip().rstrip(".")
    return f"{cau}. {them[:1].upper()}{them[1:]}." if them else f"{cau}."


def lieu_ngay(ct: CachDung) -> Fraction | None:
    """Số đơn vị liều mỗi ngày: mỗi lần × số lần ÷ số ngày của kỳ (ngày 1, tuần 7,
    tháng 30, "N ngày 1 lần" = N). None = chưa đủ ô."""
    if ct.kieu == "chu" or ct.moi_lan is None or chua_chon_khoang(ct):
        return None
    m = Fraction(ct.moi_lan)
    if ct.kieu == "cach_ngay":
        return m / (ct.moi_n_ngay or 2)
    if ct.so_lan is None:
        return None
    return m * ct.so_lan / NGAY_MOI_KY.get(ct.kieu, 1)


def moc_chu_ky(ct: CachDung) -> tuple[int, int] | None:
    """Trả hai mốc chu kỳ kinh khi nhập đủ và đúng thứ tự."""
    tu_ngay, den_ngay = ct.tu_ngay, ct.den_ngay
    if tu_ngay is None or den_ngay is None or tu_ngay > den_ngay:
        return None
    return tu_ngay, den_ngay


def goi_y_so_luong(
    lieu: Fraction, so_ngay: int, lieu_moi_kho: Fraction, he_so: Fraction
) -> int:
    """Số lượng (theo đơn vị đang chọn) đủ dùng `so_ngay` ngày — làm tròn LÊN."""
    can = math.ceil(lieu * so_ngay)
    return math.ceil(Fraction(can) / (lieu_moi_kho * he_so))


def chu_o_so(v: Any) -> str:
    """Chữ trong một ô số (0 vẫn là "0", không phải ô trống)."""
    return "" if v is None or isinstance(v, bool) else str(v).strip()


def doc_lieu_ngay(v: Any) -> Decimal | None:
    """Ô "Liều dùng" (số thuốc uống 1 ngày): "2", "0,5", 1.5 → số, tối đa 3 số lẻ.

    Trống, chữ, âm, 0, quá `LIEU_NGAY_TOI_DA` → None. Không ném."""
    s = chu_o_so(v).replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,3})?", s):
        return None
    d = Decimal(s)
    return d.normalize() if 0 < d <= LIEU_NGAY_TOI_DA else None


def doc_so_ngay_dung(v: Any) -> int | None:
    """Ô "Số ngày": số nguyên 1..`SO_NGAY_TOI_DA`; trống / rác → None. Không ném."""
    s = chu_o_so(v)
    if not re.fullmatch(r"[0-9]{1,6}", s):
        return None
    n = int(s)
    return n if 1 <= n <= SO_NGAY_TOI_DA else None


def so_luong_theo_lieu(lieu: Decimal, so_ngay: int, lieu_moi_don_vi: Fraction) -> int:
    """Liều 1 ngày × số ngày → số đơn vị bán, làm tròn LÊN (`goi_y_so_luong`).

    `lieu_moi_don_vi`: 1 đơn vị bán có bao nhiêu đơn vị liều (bán viên = 1; thuốc
    chỉ bán hộp 15 viên = 15 → 2 viên × 10 ngày = 20 viên → 2 hộp)."""
    return goi_y_so_luong(Fraction(lieu), so_ngay, lieu_moi_don_vi, Fraction(1))


def cau_so_luong(
    lieu: Decimal | None,
    so_ngay: int | None,
    don_vi_lieu: str,
    ban: str,
    lieu_moi_ban: Fraction,
) -> tuple[int, str] | None:
    """Số đơn vị bán + câu giải thích cho màn (Tuyền 03/12, Besuto: màn chỉ ghi "1 hộp"
    trông như tính sai). "2 viên × 30 ngày = 60 viên → 1 hộp (1 hộp = 60 viên)"; không
    tròn hộp thì thêm ", dư 50 viên" — khách mua nguyên hộp. Bán đúng đơn vị liều thì
    chỉ "1 viên × 10 ngày = 10 viên". Thiếu liều / số ngày → None."""
    if lieu is None or so_ngay is None:
        return None
    n = so_luong_theo_lieu(lieu, so_ngay, lieu_moi_ban)
    tong = Fraction(lieu) * so_ngay
    dv = don_vi_lieu.strip()
    dau = f"{_so_lieu_chu(lieu)} {dv} × {so_ngay} ngày = {_so_lieu_chu(tong)} {dv}"
    if lieu_moi_ban == 1 and ban.strip().casefold() == dv.casefold():
        return n, dau
    du = n * lieu_moi_ban - tong
    qc = f"1 {ban} = {_so_lieu_chu(lieu_moi_ban)} {dv}"
    if du > 0:
        qc += f", dư {_so_lieu_chu(du)} {dv}"
    return n, f"{dau} → {n} {ban} ({qc})"


__all__ = [
    "LIEU_NGAY_TOI_DA",
    "SO_NGAY_TOI_DA",
    "CachDung",
    "cau_cach_dung",
    "cau_so_luong",
    "chu_o_so",
    "doc_ct",
    "doc_lieu_ngay",
    "doc_so_ngay_dung",
    "goi_y_so_luong",
    "lieu_ngay",
    "moc_chu_ky",
    "so_luong_theo_lieu",
]
