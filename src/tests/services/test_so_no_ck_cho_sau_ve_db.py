"""Khách về rồi mới trả CHUYỂN KHOẢN (chờ xác minh) — sổ nợ phải ghi ngay.

Lỗ tìm thấy 21/12/2026 (tài chính 3d, đường bấm ngẫu nhiên của
``test_so_no_hai_chieu_db.py``): lần thu CK chờ chỉ ghi ``event_log`` cũ, không lên
bus, nên sổ nợ của lượt đã về đứng yên tới khi xác minh. Vá ở chặng 4: sự kiện
``payment.transfer_pending`` (``tai_chinh/ghi/su_kien_ck_cho.py``).

    scripts/test-nhanh.sh src/tests/services/test_so_no_ck_cho_sau_ve_db.py
"""

from __future__ import annotations

import asyncpg
import pytest

from clinicai.events.catalogue import CONG_NO, SO_NO
from clinicai.services.so_no_service import so_du_hien_tai
from tests.chay_nguoi_dua_tin import chay_ben_nhan
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_mo_phong_dong_tien_db import VIEC, _luot
from tests.services.test_thu_tien_xep_phong_mang_sang_db import _dung

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _so_va_tinh_lai(pool: asyncpg.Pool, v: str) -> tuple[int, int]:  # noqa: F811
    async with pool.acquire() as conn:
        luc = await conn.fetchval("SELECT now()")
        sd, _pid = await so_du_hien_tai(conn, CLINIC, v, luc)
        so = await conn.fetchval(
            "SELECT so_du FROM so_no WHERE visit_id = $1::uuid AND chieu = 'PHAI_THU'"
            " ORDER BY seq DESC LIMIT 1",
            v,
        )
    return int(so or 0), sd.phai_thu


async def test_ck_cho_sau_khi_ve_so_no_ghi_ngay(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca = await _dung(pool)
    v, o = await _luot(pool, ca)
    await VIEC["ve"](pool, ca, v, o)
    await chay_ben_nhan(pool, CONG_NO, SO_NO)  # worker xử lý "về" trước khi thu
    await VIEC["thu_chuyen_khoan"](pool, ca, v, o)
    await chay_ben_nhan(pool, CONG_NO, SO_NO)
    # CK chờ: tiền chưa về thì vẫn là nợ (luật sổ nợ) — sổ khớp số tính lại.
    assert await _so_va_tinh_lai(pool, v) == (300_000, 300_000)
    await VIEC["xac_minh_ck"](pool, ca, v, o)
    await chay_ben_nhan(pool, CONG_NO, SO_NO)
    assert await _so_va_tinh_lai(pool, v) == (0, 0)
    async with pool.acquire() as conn:
        n = await conn.fetchval(
            "SELECT count(*) FROM domain_event WHERE event_type ="
            " 'payment.transfer_pending' AND payload->>'visit_id' = $1",
            v,
        )
    assert n == 1
