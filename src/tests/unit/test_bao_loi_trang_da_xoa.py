"""Trang Notion của phiếu bị người dùng xoá (09/12/2026) — nhận ra đúng, không
nhầm với lỗi cả kênh. Notion giả bằng ``httpx.MockTransport``, không gọi mạng."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from clinicai.services.bao_loi_day_ra import (
    CauHinh,
    GuiRaError,
    trang_notion_da_xoa,
)

pytestmark = pytest.mark.asyncio

CH = CauHinh(
    notion_key="k",
    notion_nguon="ds-1",
    tg_token=None,
    tg_chat=None,
    tg_topic=None,
    link_goc="https://dr4women.io.vn",
)


def _notion(trang: tuple[int, dict[str, object]], bang: int = 200) -> httpx.AsyncClient:
    """Notion giả: GET trang trả ``trang``; GET bảng (data source) trả ``bang``."""

    def tra(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/pages/trang-1"):
            return httpx.Response(trang[0], json=trang[1])
        if req.url.path.endswith("/data_sources/ds-1"):
            return httpx.Response(bang, json={"object": "data_source"})
        return httpx.Response(500, json={})

    goi: Callable[[httpx.Request], httpx.Response] = tra
    return httpx.AsyncClient(transport=httpx.MockTransport(goi))


async def test_trang_trong_thung_rac_la_da_xoa() -> None:
    async with _notion((200, {"object": "page", "in_trash": True})) as c:
        assert await trang_notion_da_xoa(c, CH, "trang-1") is True


async def test_trang_con_song_khong_phai_da_xoa() -> None:
    """400 vì lý do khác (vd cột đổi tên) — trang vẫn còn ⇒ KHÔNG coi là xoá."""
    async with _notion((200, {"object": "page", "in_trash": False})) as c:
        assert await trang_notion_da_xoa(c, CH, "trang-1") is False


async def test_trang_xoa_han_404_ma_bang_van_vao_duoc() -> None:
    async with _notion((404, {"code": "object_not_found"}), bang=200) as c:
        assert await trang_notion_da_xoa(c, CH, "trang-1") is True


async def test_404_ca_bang_la_loi_ca_kenh_khong_phai_xoa_trang() -> None:
    """Mất quyền vào cả bảng cũng ra 404 — phải giữ là lỗi CẢ KÊNH, không được
    đánh dấu mọi phiếu là "đã xoá" rồi im lặng mãi."""
    async with _notion((404, {"code": "object_not_found"}), bang=404) as c:
        with pytest.raises(GuiRaError) as loi:
            await trang_notion_da_xoa(c, CH, "trang-1")
    assert loi.value.ca_kenh
