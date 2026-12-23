"""Script đo prod chỉ đọc ``scripts/do-tai-chinh-chang-0.sql`` chạy được trên
schema hiện tại — Tuyền chạy nó trên prod, vỡ cú pháp ở đó là mất một lượt."""

from __future__ import annotations

from pathlib import Path

import asyncpg
import pytest

from tests.services.test_check_in_lai_sau_hoan_tac_db import pool  # noqa: F401

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "do-tai-chinh-chang-0.sql"


def _cau_lenh() -> list[str]:
    """Các câu SQL của script, bỏ lệnh psql (``\\set``) và dòng chú thích."""
    dong = [
        d
        for d in SCRIPT.read_text(encoding="utf-8").splitlines()
        if not d.lstrip().startswith(("\\", "--"))
    ]
    return [c.strip() for c in "\n".join(dong).split(";") if c.strip()]


async def test_script_do_chay_duoc_va_chi_doc(pool: asyncpg.Pool) -> None:  # noqa: F811
    cau = _cau_lenh()
    assert any("read_only = on" in c for c in cau), "script phải tự khoá chỉ đọc"
    async with pool.acquire() as conn, conn.transaction():
        for c in cau:
            await conn.fetch(c)
