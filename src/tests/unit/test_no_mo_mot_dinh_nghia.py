"""Nợ đang mở (chờ gán lô) có MỘT định nghĩa: view `thuoc_giao_no_mo` (02/12/2026).

Trước đó điều kiện `drug_batch_id IS NULL AND huy_luc IS NULL` trên
`thuoc_giao_chua_gan_lo` được chép rời ở 10 chỗ; thêm cột `dong_no_luc` thì chỗ
nào quên là máy vẫn trừ nợ đã đóng. Chỗ đọc mới phải dùng view. Danh sách dưới chỉ
được GIẢM — mỗi chỗ cố ý cần cả dòng đã đóng (lịch sử / tổng đã giao / câu huỷ).
"""

from __future__ import annotations

from pathlib import Path

GOC = Path(__file__).resolve().parents[2] / "clinicai"

DUOC_GIU = {
    # UPDATE huỷ dòng chờ — đã kèm `dong_no_luc IS NULL`.
    "services/hoan_tac_giao_service.py",
    # Dòng thời gian Theo dõi thuốc — dòng đã đóng vẫn hiện để truy (nhãn riêng).
    "services/theo_doi_thuoc_service.py",
    # Tổng đã giao của lần thu — dòng đã đóng vẫn là thuốc khách đã nhận.
    "services/payment_service.py",
}


def test_dieu_kien_no_mo_chi_con_o_cho_duoc_giu() -> None:
    co = {
        str(f.relative_to(GOC))
        for f in GOC.rglob("*.py")
        if "drug_batch_id IS NULL" in f.read_text(encoding="utf-8")
    }
    assert co <= DUOC_GIU, (
        f"Đọc nợ chờ gán lô bằng điều kiện rời ở {sorted(co - DUOC_GIU)} — "
        "dùng view public.thuoc_giao_no_mo."
    )
