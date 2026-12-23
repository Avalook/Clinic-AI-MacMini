"""Tiền mặt của một phiếu trả hai hình thức đang ở tay ai: người LẬP hay người XÁC MINH.

Phần tiền mặt khách đưa lúc lập phiếu do người lập cầm. Tiền mặt nhận thêm sau đó
(khách không chuyển khoản mà trả nốt tiền mặt, phiếu đổi hình thức) do người xác minh
cầm. Đổi sang chuyển khoản thì trừ phần người xác minh trước, rồi mới tới phần người
lập. Huỷ phiếu thì không ai còn cầm (``sau`` = 0): người lập trả hết phần của mình,
người xác minh trả phần còn lại. Số của mỗi người không bao giờ xuống dưới 0.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class GiuTienMat:
    """``nguoi_lap``: phần tiền mặt người lập phiếu còn cầm."""

    nguoi_lap: int

    def tach(self, hinh_thuc: str | None, so: int, sau: int) -> int:
        """Tiền mặt đổi ``so`` và còn lại ``sau``: trả phần thay đổi của người lập
        (≤ 0); phần còn lại là của người xác minh. Hình thức khác: luôn 0."""
        if hinh_thuc != "CASH" or so >= 0:
            return 0
        phan = max(min(sau - self.nguoi_lap, 0), so)
        self.nguoi_lap += phan
        return phan


__all__ = ["GiuTienMat"]
