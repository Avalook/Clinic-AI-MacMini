"""Khuôn chung của danh mục sự kiện: gốc payload và một mục danh mục.

Tách khỏi `catalogue.py` (21/12/2026) để các phần danh mục tách theo khối
(`catalogue_tai_chinh.py`) dùng chung mà không nạp vòng. `catalogue.py` nạp lại
hai tên này — mọi chỗ đang `from clinicai.events.catalogue import SuKien` giữ nguyên.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict


class PayloadSuKien(BaseModel):
    """Gốc chung: payload đóng kín, không cho trường lạ."""

    model_config = ConfigDict(extra="forbid", frozen=True)


@dataclass(frozen=True)
class SuKien:
    """Một mục trong danh mục."""

    ten: str
    version: int
    aggregate_type: str
    source_module: str
    payload: type[PayloadSuKien]
    nhan: str
    # Sequence chứ không phải tuple: tuple một phần tử phải viết kèm dấu phẩy
    # cuối, và bài kiểm cú pháp SQL quét mọi dòng Python sẽ báo nhầm.
    consumers: Sequence[str] = ()
    is_public: bool = True
    # True khi sự kiện mang thông tin phải xử lý đúng thứ tự trong cùng một
    # aggregate (ví dụ: xếp phòng rồi mới bắt đầu làm).
    theo_thu_tu: bool = False


__all__ = ["PayloadSuKien", "SuKien"]
