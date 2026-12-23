"""BẤM NGẪU NHIÊN khi máy ghi sổ chạy trễ và bị giao việc hai lần (24/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_tien_mo_phong_may_tre_db.py
    MO_PHONG_RONG_HAT=100-139 scripts/test-nhanh.sh …      (thêm hạt khác)

Cùng các nút với ``test_tien_mo_phong_mo_rong_db``.
"""

# ruff: noqa: F811 — fixture pool được import từ bộ test đang có.

from __future__ import annotations

import random
from typing import Any

import asyncpg
import pytest

from clinicai.core.exceptions import ClinicAIBaseException
from tests.services.test_check_in_lai_sau_hoan_tac_db import CLINIC, pool  # noqa: F401
from tests.services.test_mo_phong_ba_so_db import _so_lieu
from tests.services.test_so_tre_va_hong_db import HAI_SO
from tests.services.test_tai_chinh_kb_dich_vu_db import _lam_truoc_thu_sau  # noqa: F401
from tests.services.test_tien_mo_phong_mo_rong_db import (
    _DOANH_THU_SQL,
    _TIEN_SQL,
    SO_BUOC,
    KhachRong,
    _hat,
)
from tests.tai_chinh_kb import BEN_NHAN, _gio, chay_ben_nhan, lech_cac_khach

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

_DEM_SO = """SELECT (SELECT count(*) FROM so_doanh_thu),
                    (SELECT count(*) FROM so_nghia_vu)"""


async def _doi_tuong(k: KhachRong) -> tuple[int, int, int]:
    """(tiền ròng, doanh thu, khách nợ) tính thẳng từ phiếu và dịch vụ lúc này."""
    return (
        int(await k.p.fetchval(_TIEN_SQL, k.pid)),
        int(await k.p.fetchval(_DOANH_THU_SQL, k.pid)),
        await k.quay_doi(),
    )


@pytest.mark.parametrize("hat", _hat())
async def test_may_ghi_so_tre_toi_cuoi_roi_nhan_lai(
    pool: asyncpg.Pool, hat: int
) -> None:
    """Máy ghi sổ nằm im cả buổi, cuối buổi mới chạy: số của TỪNG thời điểm vẫn phải
    đúng như lúc bấm. Sau đó mọi việc bị giao lại lần hai: sổ không thêm dòng nào."""
    rnd = random.Random(110_000 + hat)
    k = KhachRong(pool, rnd)
    await k.mo()
    await chay_ben_nhan(pool, *BEN_NHAN)
    dau = await _gio(pool)
    moc: list[tuple[Any, tuple[int, int, int]]] = []
    for _ in range(SO_BUOC * 8):
        ten = rnd.choice(sorted(k.nut()))
        try:
            await k.nut()[ten]()
        except (ClinicAIBaseException, AssertionError):
            continue
        k.nhat_ky.append(ten)
        moc.append((await _gio(pool), await _doi_tuong(k)))
        if len(moc) == SO_BUOC:
            break
    await chay_ben_nhan(pool, *BEN_NHAN)
    for i, (den, that) in enumerate(moc):
        tien, dt, du = await _so_lieu(pool, k.pid, dau, den)
        assert (tien, dt, du.khach_no) == that, f"hạt {hat}: {k.nhat_ky[: i + 1]}"
        async with pool.acquire() as conn:
            lech = await lech_cac_khach(conn, CLINIC, tu=dau, den=den)
        assert k.pid not in lech, f"hạt {hat}: {k.nhat_ky[: i + 1]} {lech[k.pid]}"
    truoc = tuple(await pool.fetchrow(_DEM_SO))
    await pool.execute(
        "UPDATE event_delivery SET status = 'PENDING', processed_at = NULL"
        " WHERE consumer = ANY($1::text[]) AND status = 'DONE'",
        HAI_SO,
    )
    await chay_ben_nhan(pool, *BEN_NHAN)
    assert tuple(await pool.fetchrow(_DEM_SO)) == truoc, f"hạt {hat}: ghi trùng"
