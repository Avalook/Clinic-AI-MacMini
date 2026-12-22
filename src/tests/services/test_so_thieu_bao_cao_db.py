"""Sổ thiếu việc thì báo cáo không được nói "Khớp" (lỗi T1, 22/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_so_thieu_bao_cao_db.py

Hai sổ cùng thiếu một việc thì phép cân vẫn bằng 0. Nên báo cáo phải đếm việc chưa vào
sổ, và máy canh đêm phải tính lại từ nguồn để thấy cả việc mất không dấu vết.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import asyncpg
import pytest

from clinicai.core.clock import hom_nay_vn
from clinicai.services import canh_gac_tai_chinh as cg
from clinicai.services.canh_gac import KetQuaKiem
from clinicai.services.tai_chinh import dau_ky
from clinicai.services.tai_chinh.doc.tong_hop import tong_hop_ky
from clinicai.services.tai_chinh.doi_nguon import khach_lech_nguon
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_mo_phong_dong_tien_db import _lam_xong
from tests.services.test_so_tre_va_hong_db import So
from tests.services.test_tai_chinh_kb_dich_vu_db import (  # noqa: F401
    _lam_truoc_thu_sau,
)
from tests.services.test_thu_mot_phan_db import _tra
from tests.tai_chinh_kb import BEN_NHAN, _gio, chay_ben_nhan

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _can(s: So) -> dict[str, Any]:
    async with s.p.acquire() as conn:
        kq = await tong_hop_ky(conn, CLINIC, tu=s.moc[-2], den=s.moc[-1])
    return dict(kq["can"])


async def _canh_dem(p: asyncpg.Pool) -> KetQuaKiem:
    """Máy canh chạy như đêm nay: xét cả ngày hôm nay."""
    cg._DA_TINH.clear()
    async with p.acquire() as conn:
        kq = await cg.kiem_tai_chinh(conn, hom_nay=hom_nay_vn() + timedelta(days=1))
    cg._DA_TINH.clear()
    return next(k for k in kq if k.ma == cg.MA_KHONG_CAN)


@pytest.mark.parametrize("tra_truoc", [False, True], ids=["chua-thu", "da-tra-truoc"])
async def test_viec_hong_thi_bao_cao_noi_chua_du(
    pool: asyncpg.Pool,  # noqa: F811
    tra_truoc: bool,
) -> None:
    s = await So(pool).mo(sa=2000)
    if tra_truoc:
        await _tra(pool, s.ca, s.v)
    await chay_ben_nhan(pool, *BEN_NHAN)
    await s.het_ngay()
    await _lam_xong(pool, s.ca, s.o["sa"])
    await s.dong_giao("DEAD")
    await s.het_ngay()
    can = await _can(s)
    assert can["so_khach_lech"] == 0, "dựng ca: hai sổ cùng thiếu nên phép cân bằng 0"
    assert (can["khop"], can["tinh_trang"]) == (False, "CHUA_DU")
    assert can["chua_vao_so"]["hong"] >= 1
    canh = await _canh_dem(pool)
    assert canh.co_chuyen is True and "chưa vào sổ" in canh.noi_dung
    # Chạy lại được thì báo cáo tự hết nhắc.
    await s.dong_giao("RETRY")
    await chay_ben_nhan(pool, *BEN_NHAN)
    can = await _can(s)
    assert (can["khop"], can["tinh_trang"]) == (True, "KHOP")
    assert can["chua_vao_so"] == {"dang_cho": 0, "hong": 0, "luot_dau_ky_hong": 0}


async def test_viec_dang_cho_khong_bi_goi_la_hong(pool: asyncpg.Pool) -> None:  # noqa: F811
    s = await So(pool).mo(sa=2000)
    await chay_ben_nhan(pool, *BEN_NHAN)
    await s.het_ngay()
    await _lam_xong(pool, s.ca, s.o["sa"])
    await s.het_ngay()
    can = await _can(s)
    assert can["tinh_trang"] == "DANG_CHO"
    assert can["chua_vao_so"]["dang_cho"] >= 1 and can["chua_vao_so"]["hong"] == 0
    await chay_ben_nhan(pool, *BEN_NHAN)
    assert (await _can(s))["tinh_trang"] == "KHOP"


async def test_viec_da_ghi_bu_thi_khong_con_tinh_la_thieu(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Việc hỏng được việc sau ghi bù (T2): sổ đủ, báo cáo không được báo thiếu."""
    s = await So(pool).mo(sa=2000)
    await chay_ben_nhan(pool, *BEN_NHAN)
    await s.het_ngay()
    await _lam_xong(pool, s.ca, s.o["sa"])
    await s.dong_giao("DEAD")
    await _tra(pool, s.ca, s.v)
    await chay_ben_nhan(pool, *BEN_NHAN)
    await s.het_ngay()
    can = await _can(s)
    assert (can["tinh_trang"], can["chua_vao_so"]["hong"]) == ("KHOP", 0)


async def test_viec_mat_khong_dau_vet_may_canh_van_thay(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Dòng giao đóng DONE mà sổ không có gì: chỉ tính lại từ nguồn mới thấy."""
    while await dau_ky.nap_mot_vong(pool):  # chưa nạp đầu kỳ thì chưa đối chiếu
        pass
    s = await So(pool).mo(sa=2000)
    await chay_ben_nhan(pool, *BEN_NHAN)

    async def lech() -> bool:
        async with pool.acquire() as conn:
            kq = await khach_lech_nguon(conn, CLINIC, tu=s.moc[0], den=await _gio(pool))
        return s.pid in kq

    assert not await lech()
    await _lam_xong(pool, s.ca, s.o["sa"])
    assert not await lech(), "việc đang chờ ghi không phải việc mất"
    await s.dong_giao("DONE")
    assert await lech()
    canh = await _canh_dem(pool)
    assert canh.co_chuyen is True and "tính lại" in canh.noi_dung
    # Một việc sau của cùng khách kéo sổ về đúng.
    await _tra(pool, s.ca, s.v)
    await chay_ben_nhan(pool, *BEN_NHAN)
    assert not await lech()
