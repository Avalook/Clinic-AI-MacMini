"""Canh gác tài chính mỗi đêm (kế hoạch tài chính chặng 4).

    scripts/test-nhanh.sh src/tests/services/test_canh_gac_tai_chinh_db.py

Phép cân trên sổ thật: khung KB (``tests/tai_chinh_kb``). Ở đây: đếm đúng, tính
một lần mỗi ngày, lỗi không làm chết vòng canh gác.
"""

from __future__ import annotations

from datetime import date

import asyncpg
import pytest

from clinicai.services import canh_gac_tai_chinh as cg
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    pool,
)

NGAY = date(2026, 12, 21)


def test_danh_gia_dem_dung_va_khong_ten_khach() -> None:
    kq = cg.danh_gia_tai_chinh(
        NGAY, {"pk": {"khach-a": 500_000, "khach-b": -200_000}}, {"pk": (1, -30_000)}
    )
    can, vi = kq
    assert (can.ma, can.co_chuyen) == (cg.MA_KHONG_CAN, True)
    assert "2 khách" in can.noi_dung and "300,000đ" in can.noi_dung
    assert "khach-a" not in can.noi_dung, "cảnh báo có thể đi Telegram: không id khách"
    assert (vi.ma, vi.co_chuyen) == (cg.MA_VI_AM, True)
    on = cg.danh_gia_tai_chinh(NGAY, {"pk": {}}, {"pk": (0, 0)})
    assert [k.co_chuyen for k in on] == [False, False], "ổn → đóng cảnh báo cũ"


@pytest.mark.db
@pytest.mark.asyncio
async def test_tinh_mot_lan_moi_ngay(pool: asyncpg.Pool) -> None:  # noqa: F811
    cg._DA_TINH.clear()
    async with pool.acquire() as conn:
        dau = await cg.kiem_tai_chinh(conn, hom_nay=NGAY)
        lai = await cg.kiem_tai_chinh(conn, hom_nay=NGAY)
    assert {k.ma for k in dau} == {cg.MA_KHONG_CAN, cg.MA_VI_AM}
    assert all(isinstance(k.co_chuyen, bool) for k in dau)
    assert [k.co_chuyen for k in lai] == [None, None], "phút sau: giữ nguyên"
    cg._DA_TINH.clear()


@pytest.mark.db
@pytest.mark.asyncio
async def test_loi_khong_lam_chet_vong(
    pool: asyncpg.Pool,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def hong(*_a: object, **_k: object) -> dict[str, int]:
        raise RuntimeError("sổ hỏng")

    monkeypatch.setattr(cg, "lech_cac_khach", hong)
    cg._DA_TINH.clear()
    async with pool.acquire() as conn:
        assert await cg.kiem_tai_chinh(conn, hom_nay=NGAY) == []
    assert NGAY.replace(day=20) in cg._DA_TINH, "nhớ cả lần lỗi: không đọc lại mỗi phút"
    cg._DA_TINH.clear()
