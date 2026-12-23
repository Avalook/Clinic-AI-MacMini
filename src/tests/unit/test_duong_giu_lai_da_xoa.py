"""Đường cũ "giữ lại tiền thừa" + chiều PHAI_TRA của sổ nợ — luật 2 (thiet-ke-code.md).

Tài chính chặng 3d (Tuyền chốt 21/12/2026): tiền thừa tự nằm trong VÍ khách (sổ
nghĩa vụ); check-out không chặn vì tiền thừa; bảng `tien_thua_giu_lai` chỉ còn lịch
sử (Postgres cấm ghi — migration 20261221170000). Việc tồn / quầy đọc ví từ sổ nghĩa
vụ, không đọc chiều PHAI_TRA của sổ nợ cũ.

- Lệnh / cửa / nút / hàm đọc "giữ lại" không được sống lại: mốc 0.
- Chiều PHAI_TRA của sổ nợ NGỪNG GHI từ chặng 4 (báo cáo tiền thừa + việc tiền
  đọc ví ở sổ nghĩa vụ): chữ `PHAI_TRA` trong code = mốc 0 ở MỌI tệp, kể cả
  `so_no_service.py` (dòng chú thích không tính).
"""

from __future__ import annotations

import re
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2]
_CODE = ("*.py", "*.ts", "*.tsx")

#: Dấu của đường ghi "giữ lại": cửa API, hành động proxy, lớp dịch vụ, lệnh ghi bảng.
_DAU_GIU_LAI = re.compile(
    r"giu-lai-tien-thua|giu_lai_tien_thua|TienThuaService|giu_lai_dang_co"
    # Chặng 4: khách còn nợ đọc sổ nghĩa vụ — bộ đọc số dư mở của sổ nợ đã xoá.
    r"|doc_so_du_mo|quay_cua_no"
    r"|INSERT\s+INTO\s+(public\.)?tien_thua_giu_lai"
    r"|UPDATE\s+(public\.)?tien_thua_giu_lai"
)


def _tep_code() -> list[Path]:
    out: list[Path] = []
    for thu_muc in (_SRC / "clinicai", _SRC / "dashboard"):
        for mau in _CODE:
            out += [
                p
                for p in thu_muc.rglob(mau)
                if "node_modules" not in p.parts and ".next" not in p.parts
            ]
    return sorted(out)


def _la_chu_thich(dong: str) -> bool:
    s = dong.strip()
    return s.startswith(("#", "//", "*", "/*", "--"))


def test_duong_giu_lai_tien_thua_da_xoa_het() -> None:
    con = [
        f"{p.relative_to(_SRC)}:{i}"
        for p in _tep_code()
        for i, dong in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if _DAU_GIU_LAI.search(dong) and not _la_chu_thich(dong)
    ]
    assert con == [], (
        f"Đường 'giữ lại tiền thừa' sống lại ở {con}. Đã bỏ 21/12/2026: tiền thừa "
        "tự vào ví khách (sổ nghĩa vụ) — xem docs/KE-HOACH-TAI-CHINH.md chặng 3d."
    )


def test_chieu_phai_tra_cua_so_no_da_ngung_het() -> None:
    con = [
        f"{p.relative_to(_SRC)}:{i}"
        for p in _tep_code()
        for i, dong in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if "PHAI_TRA" in dong and not _la_chu_thich(dong)
    ]
    assert con == [], (
        f"Chiều PHAI_TRA của sổ nợ cũ sống lại ở {con}. Đã ngừng ghi từ chặng 4: "
        "phòng khám nợ khách đọc ở sổ nghĩa vụ (tai_chinh/doc/nghia_vu.py)."
    )
