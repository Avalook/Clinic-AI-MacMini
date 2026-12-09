"""Ảnh/video phiếu báo lỗi lên ô Tệp của trang Notion (09/12/2026), Postgres
thật. Notion giả bằng ``httpx.MockTransport``; đọc tệp giả — không mạng, không ổ.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import asyncpg
import httpx
import pytest

from clinicai.api.identity import StaffIdentity
from clinicai.services import bao_loi_tep_notion as btn
from clinicai.services.bao_loi_day_ra import TRANG_DA_XOA, CauHinh
from clinicai.services.bao_loi_noi_dung import O_TEP
from clinicai.services.bao_loi_service import BaoLoiService
from tests.services.test_bao_loi_db import _du_lieu, _hai_nguoi, pool

CLINIC = "a0000000-0000-4000-8000-000000000001"

__all__ = ["pool"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

CH = CauHinh(
    notion_key="k",
    notion_nguon="ds",
    tg_token=None,
    tg_chat=None,
    tg_topic=None,
    link_goc="https://dr4women.io.vn",
)
MB = 1024 * 1024


class NotionGia:
    """Ghi lại mọi lượt gọi. ``xoa`` = trang người dùng đã xoá (thùng rác);
    ``hong`` = mã trả cho MỌI lượt (sập cả kênh); ``hong_gan`` = mã trả khi gắn."""

    def __init__(self, mp: pytest.MonkeyPatch) -> None:
        self.goi: list[tuple[str, str, bytes]] = []
        self.gan: dict[str, list[dict[str, Any]]] = {}
        self.xoa: set[str] = set()
        self.hong: int | None = None
        self.hong_gan: int | None = None
        self._so = 0
        tp = httpx.MockTransport(self._tra)
        mp.setattr(btn, "_khach_tai_tep", lambda: httpx.AsyncClient(transport=tp))

        async def khuc(t: dict[str, Any]) -> AsyncIterator[bytes]:
            con = int(t["so_byte"])
            while con > 0:
                n = min(btn.KHUC, con)
                con -= n
                yield b"x" * n

        mp.setattr(btn, "_khuc_tep", khuc)

    def _tra(self, req: httpx.Request) -> httpx.Response:
        duong = req.url.path.removeprefix("/v1")
        self.goi.append((req.method, duong, req.content))
        if self.hong:
            return httpx.Response(self.hong, json={"code": "unauthorized"})
        if req.method == "POST" and duong == "/file_uploads":
            self._so += 1
            return httpx.Response(200, json={"id": f"up-{self._so}"})
        if req.method == "POST" and duong.startswith("/file_uploads/"):
            return httpx.Response(200, json={"status": "uploaded"})
        trang = duong.removeprefix("/pages/")
        if req.method == "PATCH":
            if trang in self.xoa:
                return httpx.Response(400, json={"code": "validation_error"})
            if self.hong_gan:
                return httpx.Response(self.hong_gan, json={"code": "loi"})
            import json

            self.gan[trang] = json.loads(req.content)["properties"][O_TEP]["files"]
            return httpx.Response(200, json={"id": trang})
        if req.method == "GET" and duong.startswith("/pages/"):
            return httpx.Response(200, json={"in_trash": trang in self.xoa})
        return httpx.Response(500, json={})

    def dem(self, method: str, dau: str) -> int:
        return sum(1 for m, d, _ in self.goi if m == method and d.startswith(dau))


async def _chen_tep(
    pool: asyncpg.Pool, pid: str, nv: StaffIdentity, so_byte: int = 1000
) -> str:
    return str(
        await pool.fetchval(
            "INSERT INTO phieu_bao_loi_tep (clinic_id, phieu_id, khoa, mime, loai,"
            " ten_goc, so_byte, sha256, tai_len_boi_staff_id)"
            " VALUES ($1::uuid, $2::uuid, $3, 'image/png', 'ANH', $4, $5, 'x',"
            " $6::uuid) RETURNING id::text",
            CLINIC,
            pid,
            f"test/{uuid.uuid4().hex}",
            f"chup-{uuid.uuid4().hex[:6]}.png",
            so_byte,
            nv.staff_id,
        )
    )


async def _phieu_co_trang(
    pool: asyncpg.Pool, trang: str | None = "trang-1"
) -> tuple[str, StaffIdentity]:
    nv, _ = await _hai_nguoi(pool)
    pid = str((await BaoLoiService(pool).gui(identity=nv, du_lieu=_du_lieu()))["id"])
    await pool.execute(
        "INSERT INTO phieu_bao_loi_day_ra (phieu_id, clinic_id, notion_page_id)"
        " VALUES ($1::uuid, $2::uuid, $3)",
        pid,
        CLINIC,
        trang,
    )
    return pid, nv


async def _so(pool: asyncpg.Pool, tep_id: str) -> asyncpg.Record | None:
    return await pool.fetchrow(
        "SELECT * FROM phieu_bao_loi_tep_notion WHERE tep_id = $1::uuid", tep_id
    )


async def test_chua_co_trang_thi_chua_tai(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = NotionGia(monkeypatch)
    pid, nv = await _phieu_co_trang(pool, trang=None)
    await _chen_tep(pool, pid, nv)
    assert await btn.vong_tep_notion(pool, CH) == {"gan": 0, "loi": 0}
    assert gia.goi == []


async def test_tai_va_gan_ca_mang_roi_vong_sau_im(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = NotionGia(monkeypatch)
    pid, nv = await _phieu_co_trang(pool)
    a, b = await _chen_tep(pool, pid, nv), await _chen_tep(pool, pid, nv)

    assert (await btn.vong_tep_notion(pool, CH))["gan"] == 2
    assert [f["file_upload"]["id"] for f in gia.gan["trang-1"]] == ["up-1", "up-2"]
    assert all(f["type"] == "file_upload" for f in gia.gan["trang-1"])
    for t in (a, b):
        so = await _so(pool, t)
        assert so is not None and so["gan_luc"] is not None and so["loi"] is None

    truoc = len(gia.goi)
    await btn.vong_tep_notion(pool, CH)
    assert len(gia.goi) == truoc, "đã gắn hết — vòng sau không gọi Notion"

    # Tệp thứ 3 gửi thêm: chỉ tải tệp mới, ô ghi lại ĐỦ 3 (dùng lại id cũ).
    await _chen_tep(pool, pid, nv)
    await btn.vong_tep_notion(pool, CH)
    assert gia.dem("POST", "/file_uploads") - gia.dem("POST", "/file_uploads/") == 3
    ids = [f["file_upload"]["id"] for f in gia.gan["trang-1"]]
    assert ids == ["up-1", "up-2", "up-3"]


async def test_tep_lon_chia_khuc_10mb(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = NotionGia(monkeypatch)
    pid, nv = await _phieu_co_trang(pool)
    await _chen_tep(pool, pid, nv, so_byte=25 * MB)
    await btn.vong_tep_notion(pool, CH)
    tao = next(c for m, d, c in gia.goi if m == "POST" and d == "/file_uploads")
    assert b'"number_of_parts":3' in tao.replace(b" ", b"")
    assert gia.dem("POST", "/file_uploads/up-1/send") == 3
    assert gia.dem("POST", "/file_uploads/up-1/complete") == 1


async def test_tep_nho_mot_luot_khong_complete(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = NotionGia(monkeypatch)
    pid, nv = await _phieu_co_trang(pool)
    await _chen_tep(pool, pid, nv, so_byte=btn.KHUC)  # đúng 10MB: vẫn một lượt
    await btn.vong_tep_notion(pool, CH)
    assert gia.dem("POST", "/file_uploads/up-1/send") == 1
    assert gia.dem("POST", "/file_uploads/up-1/complete") == 0


async def test_trang_da_xoa_thi_bo_qua_khong_thu_mai(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = NotionGia(monkeypatch)
    pid, nv = await _phieu_co_trang(pool)
    t = await _chen_tep(pool, pid, nv)
    gia.xoa.add("trang-1")
    await btn.vong_tep_notion(pool, CH)
    so = await _so(pool, t)
    assert so is not None and so["loi"] == TRANG_DA_XOA and so["gan_luc"] is None
    truoc = len(gia.goi)
    await btn.vong_tep_notion(pool, CH)
    assert len(gia.goi) == truoc


async def test_ca_kenh_sap_thi_ghi_loi_va_vong_sau_lam_lai(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = NotionGia(monkeypatch)
    pid, nv = await _phieu_co_trang(pool)
    t = await _chen_tep(pool, pid, nv)
    gia.hong = 401
    assert (await btn.vong_tep_notion(pool, CH))["loi"] == 1
    so = await _so(pool, t)
    assert so is not None and "401" in so["loi"] and "k" not in so["loi"].split()
    gia.hong = None
    assert (await btn.vong_tep_notion(pool, CH))["gan"] == 1


async def test_tai_qua_50_phut_chua_gan_thi_tai_lai(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Notion cho 1 giờ để gắn; quá hạn mà dùng id cũ là 400 mãi."""
    gia = NotionGia(monkeypatch)
    pid, nv = await _phieu_co_trang(pool)
    t = await _chen_tep(pool, pid, nv)
    gia.hong_gan = 503
    await btn.vong_tep_notion(pool, CH)
    so = await _so(pool, t)
    assert so is not None and so["upload_id"] == "up-1" and so["gan_luc"] is None

    gia.hong_gan = None
    await btn.vong_tep_notion(pool, CH)  # còn hạn: dùng lại up-1, không tải lại
    assert [f["file_upload"]["id"] for f in gia.gan["trang-1"]] == ["up-1"]

    await pool.execute(
        "UPDATE phieu_bao_loi_tep_notion SET gan_luc = NULL,"
        " tai_luc = now() - interval '51 minutes' WHERE tep_id = $1::uuid",
        t,
    )
    await btn.vong_tep_notion(pool, CH)
    assert [f["file_upload"]["id"] for f in gia.gan["trang-1"]] == ["up-2"]


async def test_chua_cau_hinh_notion_thi_khong_lam_gi(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = NotionGia(monkeypatch)
    pid, nv = await _phieu_co_trang(pool)
    await _chen_tep(pool, pid, nv)
    tat = CauHinh(None, None, None, None, None, "https://dr4women.io.vn")
    assert await btn.vong_tep_notion(pool, tat) == {"gan": 0, "loi": 0}
    assert gia.goi == []


def test_ten_tep_khong_co_ten_goc() -> None:
    assert btn.ten_tep({"mime": "video/mp4", "loai": "VIDEO"}, 2) == "video-2.mp4"
    assert btn.ten_tep({"ten_goc": "a" * 150}, 1) == "a" * 100
