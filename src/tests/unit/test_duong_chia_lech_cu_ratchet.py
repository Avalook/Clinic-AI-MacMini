"""Đường cũ "chia lệch theo thuốc" — chỉ được giảm (luật 2, thiet-ke-code.md).

Từ 02/12/2026 kiểm ca đếm theo lô ghi lệch thẳng vào đúng lô. `ap_lech_chia` (thừa →
lô nhập gần nhất, thiếu → lô gần hết hạn) chỉ còn sống cho:
  1. `kiem_ke_ca_service.dieu_chinh_theo_kiem_ke` — phiếu cũ / bản sửa theo thuốc;
  2. `kiem_ca_theo_lo.ap_lech_dong` — dòng không có số lô (phiếu cũ);
  3. `kiem_ca_theo_lo.ap_lech_dong` — phần "đã giao chưa gắn lô" (không thuộc lô nào);
  4. `lech_kiem_ke_service.sua_so_sau_cung` — chỉ dòng KHÔNG đếm theo lô (dòng theo
     lô bị chặn 409).
Thêm chỗ gọi thứ năm ⇒ test đỏ. Bớt được ⇒ hạ `MOC`.
"""

from __future__ import annotations

import re
from pathlib import Path

_SRC = Path(__file__).resolve().parents[2] / "clinicai"

MOC = 4


def test_cho_goi_ap_lech_chia_chi_duoc_giam() -> None:
    cho = [
        f"{p.relative_to(_SRC)}:{i}"
        for p in sorted(_SRC.rglob("*.py"))
        for i, dong in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if re.search(r"\bap_lech_chia\(", dong) and "def ap_lech_chia" not in dong
    ]
    assert len(cho) <= MOC, (
        f"Đường chia lệch theo thuốc có {len(cho)} chỗ gọi (mốc {MOC}): {cho}. "
        "Kiểm ca theo lô phải ghi vào đúng lô — đừng gọi thêm `ap_lech_chia`."
    )
    assert cho, "Bộ đếm hỏng: không thấy chỗ gọi nào (đổi tên hàm thì sửa test)."
