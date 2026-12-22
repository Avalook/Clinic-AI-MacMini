"""Khung chung của các cửa đọc báo cáo tài chính: kiểm quyền, một ảnh chụp dữ liệu,
trần danh sách. Danh sách có trần; ``tong`` và ``so_dong`` luôn tính trên ĐỦ dòng."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from typing import Any

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.core.tran import canh_bao_neu_day
from clinicai.permissions.can import doi_quyen
from clinicai.services.tai_chinh.doc.tong_hop import QUYEN_XEM

#: Trần số dòng một danh sách truy ngược.
TRAN_DONG = 300


def goi_danh_sach(
    ten_bang: str, dong: Sequence[Any], *, so_dong: int, tong: int
) -> dict[str, Any]:
    """``bi_cat`` báo khi danh sách không hiện hết."""
    if so_dong > len(dong):
        canh_bao_neu_day(ten_bang, so_dong, TRAN_DONG)
    return {
        "tong": tong,
        "so_dong": so_dong,
        "bi_cat": so_dong > len(dong),
        "dong": list(dong),
    }


@asynccontextmanager
async def phien_doc(
    pool: asyncpg.Pool, identity: StaffIdentity
) -> AsyncGenerator[asyncpg.Connection, None]:
    """Kết nối đã kiểm quyền, MỘT ảnh chụp dữ liệu: người đưa tin ghi sổ giữa hai câu
    đọc thì tổng theo dịch vụ sẽ lệch tổng doanh thu một nhịp."""
    async with pool.acquire() as conn:
        await doi_quyen(conn, identity, QUYEN_XEM)
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            yield conn


__all__ = ["TRAN_DONG", "goi_danh_sach", "phien_doc"]
