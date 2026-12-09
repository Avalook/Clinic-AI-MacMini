"""Vòng đẩy phiếu báo lỗi ra Notion / Telegram (09/12/2026), Postgres thật.

Notion / Telegram được thay bằng hàm ghi lại lượt gọi — test không gọi mạng.
"""

from __future__ import annotations

from typing import Any

import asyncpg
import pytest

from clinicai.services import bao_loi_day_ra
from clinicai.services.bao_loi_day_ra import CauHinh, day_ra_mot_vong
from clinicai.services.bao_loi_service import BaoLoiService
from tests.services.test_bao_loi_db import _du_lieu, _hai_nguoi, pool

__all__ = ["pool"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

CH = CauHinh(
    notion_key="k",
    notion_nguon="ds",
    tg_token="t",
    tg_chat="-1003672911684",
    tg_topic=5657,
    link_goc="https://dr4women.io.vn",
)


class Gia:
    """Thay Notion + Telegram; ``hong`` = kênh đang sập."""

    def __init__(self, mp: pytest.MonkeyPatch) -> None:
        self.tin: list[str] = []
        self.notion: list[tuple[str | None, dict[str, Any]]] = []
        self.hong: set[str] = set()
        mp.setattr(bao_loi_day_ra, "gui_telegram", self._tg)
        mp.setattr(bao_loi_day_ra, "ghi_notion", self._notion)
        mp.setattr(bao_loi_day_ra, "LO_MOI_VONG", 1000)

    async def _tg(self, _c: object, ch: CauHinh, chu: str) -> None:
        assert ch.tg_topic == 5657
        if "telegram" in self.hong:
            raise RuntimeError("telegram 400: chat not found")
        self.tin.append(chu)

    async def _notion(
        self, _c: object, _ch: CauHinh, page_id: str | None, props: dict[str, Any]
    ) -> str:
        if "notion" in self.hong:
            raise RuntimeError("notion 404: object_not_found")
        self.notion.append((page_id, props))
        return page_id or f"trang-{len(self.notion)}"

    def cua(self, phieu_id: str) -> list[tuple[str | None, dict[str, Any]]]:
        return [
            n
            for n in self.notion
            if n[1]["Mã phiếu"]["rich_text"][0]["text"]["content"] == phieu_id
        ]

    def tin_cua(self, phieu_id: str) -> list[str]:
        return [t for t in self.tin if phieu_id in t]


async def _so(pool: asyncpg.Pool, phieu_id: str) -> asyncpg.Record | None:
    return await pool.fetchrow(
        "SELECT * FROM phieu_bao_loi_day_ra WHERE phieu_id = $1::uuid", phieu_id
    )


async def test_phieu_moi_bao_mot_lan_va_cap_nhat_khi_doi_trang_thai(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = Gia(monkeypatch)
    nv, ql = await _hai_nguoi(pool)
    svc = BaoLoiService(pool)
    pid = (await svc.gui(identity=nv, du_lieu=_du_lieu()))["id"]

    await day_ra_mot_vong(pool, CH)
    assert len(gia.tin_cua(pid)) == 1
    tao = gia.cua(pid)
    assert len(tao) == 1 and tao[0][0] is None, "lần đầu: TẠO trang"
    assert tao[0][1]["Trạng thái"] == {"select": {"name": "Mới"}}
    so = await _so(pool, pid)
    assert so is not None and so["telegram_luc"] is not None
    trang = so["notion_page_id"]
    assert trang

    await day_ra_mot_vong(pool, CH)
    assert len(gia.tin_cua(pid)) == 1 and len(gia.cua(pid)) == 1, "không đổi → im"

    await svc.ghi_xu_ly(identity=ql, phieu_id=pid, trang_thai="da_sua", ghi_chu="xong")
    await day_ra_mot_vong(pool, CH)
    sau = gia.cua(pid)
    assert len(sau) == 2 and sau[1][0] == trang, "đổi trạng thái → SỬA đúng trang cũ"
    assert sau[1][1]["Trạng thái"] == {"select": {"name": "Đã sửa"}}
    assert sau[1][1]["Ghi chú xử lý"]["rich_text"][0]["text"]["content"] == "xong"
    assert len(gia.tin_cua(pid)) == 1, "đổi trạng thái không báo Telegram lại"


async def test_kenh_sap_thi_ghi_loi_va_vong_sau_day_lai(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = Gia(monkeypatch)
    nv, _ = await _hai_nguoi(pool)
    pid = (await BaoLoiService(pool).gui(identity=nv, du_lieu=_du_lieu()))["id"]
    gia.hong = {"notion", "telegram"}

    dem = await day_ra_mot_vong(pool, CH)  # không ném
    assert dem["loi"] >= 1
    so = await _so(pool, pid)
    assert so is not None and so["notion_page_id"] is None
    assert so["telegram_luc"] is None and so["loi_cuoi"]

    gia.hong = set()
    await day_ra_mot_vong(pool, CH)
    so = await _so(pool, pid)
    assert so is not None and so["notion_page_id"] and so["loi_cuoi"] is None
    assert len(gia.tin_cua(pid)) == 1 and len(gia.cua(pid)) == 1


async def test_chua_cau_hinh_thi_khong_dung_gi(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = Gia(monkeypatch)
    nv, _ = await _hai_nguoi(pool)
    pid = (await BaoLoiService(pool).gui(identity=nv, du_lieu=_du_lieu()))["id"]
    tat = CauHinh(None, None, None, None, None, "https://x")
    assert await day_ra_mot_vong(pool, tat) == {"telegram": 0, "notion": 0, "loi": 0}
    assert gia.tin == [] and gia.notion == []
    assert await _so(pool, pid) is None


async def test_chi_bat_notion_thi_khong_gui_telegram(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = Gia(monkeypatch)
    nv, _ = await _hai_nguoi(pool)
    pid = (await BaoLoiService(pool).gui(identity=nv, du_lieu=_du_lieu()))["id"]
    chi_notion = CauHinh("k", "ds", None, None, None, "https://x")
    await day_ra_mot_vong(pool, chi_notion)
    assert gia.tin_cua(pid) == [] and len(gia.cua(pid)) == 1
