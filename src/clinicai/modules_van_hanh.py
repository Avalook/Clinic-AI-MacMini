"""Bản khai module "Vận hành, báo cáo, lịch sử thao tác" (09/12/2026).

Tách khỏi `modules.py` vì tệp ấy đã quá trần kích thước (chỉ được giảm —
`scripts/tran-kich-thuoc.json`); `modules.py` chỉ giữ một dòng gọi. Mẫu:
`modules_don_thuoc_quoc_gia.py`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from clinicai.modules import Module


def khai_module_van_hanh() -> Module:
    """Phiếu báo lỗi nhân viên + sổ xử lý + tệp kèm + sổ đẩy ra Notion/Telegram."""
    # Nạp muộn: `modules.py` gọi hàm này lúc dựng MODULE (lớp Module đã có).
    from clinicai.modules import Module

    return Module(
        ma="van_hanh",
        ten="Vận hành, báo cáo, lịch sử thao tác",
        quyen=["report.view", "ops.view", "audit.view", "giamsat.view"],
        bang=[
            "phieu_bao_loi",
            "phieu_bao_loi_xu_ly",
            "phieu_bao_loi_tep",
            "phieu_bao_loi_day_ra",
            "phieu_bao_loi_tep_notion",
        ],
    )


__all__ = ["khai_module_van_hanh"]
