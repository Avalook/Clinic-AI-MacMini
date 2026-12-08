"""Đọc thân yêu cầu JSON dạng dict — rác / rỗng / không phải dict thì `{}`, không ném.

Dùng ở chỗ phải đọc thân THÔ (cửa quyền cần một trường của thân trước khi lệnh chạy,
lệnh nhận thân tuỳ dạng). Starlette giữ thân trong bộ nhớ sau lần đọc đầu, đọc lại
được.
"""

from __future__ import annotations

from typing import Any

from fastapi import Request


async def than_json(request: Request) -> dict[str, Any]:
    try:
        than = await request.json()
    except ValueError:
        return {}
    return than if isinstance(than, dict) else {}
