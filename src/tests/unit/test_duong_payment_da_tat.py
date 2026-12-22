"""Bảng `payment` (hình chiếu "khoản hiện đã thu") NGỪNG GHI — luật 2.

Tài chính chặng 6 (22/12/2026): mỗi lần thu là một dòng `payment_cycle`; "đã thu
chưa" = có lần `payment_cycle` PAID. Bảng `payment` chỉ còn lịch sử trước 22/12.

- Lệnh ghi `payment` trong code: mốc 0.
- Màn nghe tin bảng `payment`: mốc 0 (không ai ghi nữa → tin không bao giờ đến).
- Chỗ còn ĐỌC `payment`: chỉ được giảm. Hiện còn 3 — luật chặn "tiền dịch vụ cũ
  không truy được dòng" (`finance_gate.py`, `bill_service.py` x2) đọc dòng lịch sử đã
  đóng băng; bỏ khi DROP bảng.
"""

from __future__ import annotations

import re
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2]

_GHI = re.compile(r"(INSERT\s+INTO|UPDATE)\s+(public\.)?payment(?![_\w])", re.I)
_DOC = re.compile(r"(FROM|JOIN)\s+(public\.)?payment(?![_\w])", re.I)
_NGHE = re.compile(r"""["']payment["']""")

#: Mốc chỗ còn đọc — chỉ được hạ.
MOC_DOC = 3


def _dong(thu_muc: Path, *mau: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for m in mau:
        for p in sorted(thu_muc.rglob(m)):
            if "node_modules" in p.parts or ".next" in p.parts:
                continue
            for i, dong in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                s = dong.strip()
                if not s.startswith(("#", "//", "*", "--")):
                    out.append((f"{p.relative_to(_SRC)}:{i}", dong))
    return out


def test_khong_con_lenh_ghi_payment() -> None:
    con = [vi_tri for vi_tri, d in _dong(_SRC / "clinicai", "*.py") if _GHI.search(d)]
    assert con == [], (
        f"Lệnh ghi bảng `payment` sống lại ở {con}. Đã ngừng 22/12/2026: sự thật "
        "là `payment_cycle` + `payment_bill_line` (docs/KE-HOACH-TAI-CHINH.md chặng 6)."
    )


def test_cho_doc_payment_chi_duoc_giam() -> None:
    con = [vi_tri for vi_tri, d in _dong(_SRC / "clinicai", "*.py") if _DOC.search(d)]
    assert len(con) <= MOC_DOC, (
        f"Thêm chỗ đọc bảng `payment` ({con}). Đọc `payment_cycle` status='PAID'."
    )


def test_man_khong_nghe_bang_payment() -> None:
    con = [
        vi_tri
        for vi_tri, d in _dong(_SRC / "dashboard" / "app", "*.ts", "*.tsx")
        if _NGHE.search(d)
    ]
    assert con == [], (
        f"Màn còn nghe tin bảng `payment` ở {con} — bảng không còn ai ghi; "
        "nghe `payment_cycle`."
    )
