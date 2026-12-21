"""Lỗ đã biết của sổ nợ cũ: khách về rồi mới trả CHUYỂN KHOẢN (chờ xác minh).

Tìm thấy 21/12/2026 khi bỏ "giữ lại" (tài chính 3d) làm đổi đường bấm ngẫu nhiên
của ``test_so_no_hai_chieu_db.py``. Có từ trước: lần thu CK chờ xác minh không phát
sự kiện (``payment_service`` — ``if not dien_tu``) nên sổ nợ không tính lại cho
lượt đã về; luật tính lại (``so_du_hien_tai``) coi CK chờ là khách còn nợ. Sửa ở
chặng 4 (sổ nợ) — test này đỏ (XPASS) ngay khi lỗ được vá, nhắc bỏ dấu xfail.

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


@pytest.mark.xfail(
    strict=True,
    reason="CK chờ xác minh không phát sự kiện → sổ nợ của lượt đã về đứng yên."
    " Sửa ở chặng 4 (sổ nợ).",
)
async def test_ck_cho_sau_khi_ve_so_no_dung_yen(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca = await _dung(pool)
    v, o = await _luot(pool, ca)
    await VIEC["ve"](pool, ca, v, o)
    await chay_ben_nhan(pool, CONG_NO, SO_NO)  # worker xử lý "về" trước khi thu
    await VIEC["thu_chuyen_khoan"](pool, ca, v, o)
    await chay_ben_nhan(pool, CONG_NO, SO_NO)
    async with pool.acquire() as conn:
        luc = await conn.fetchval("SELECT now()")
        sd, _pid = await so_du_hien_tai(conn, CLINIC, v, luc)
        so = await conn.fetchval(
            "SELECT so_du FROM so_no WHERE visit_id = $1::uuid AND chieu = 'PHAI_THU'"
            " ORDER BY seq DESC LIMIT 1",
            v,
        )
    assert sd.cua("PHAI_THU") == 300_000
    assert int(so or 0) == 300_000
