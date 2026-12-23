"""Quầy lập phiếu (tài chính 1c), database thật.

Thu tiền và hoàn tiền đều để lại MỘT dòng ``quay_lap_phieu`` ngay lúc tạo phiếu:
cơ sở người thu đang làm, ca, trạm theo lịch trực, nguồn. Sổ chỉ thêm.
"""

from __future__ import annotations

import asyncpg
import pytest

from clinicai.core.shifts import CAC_CA
from clinicai.services.hoan_tien_service import HoanTienService
from tests.services.test_tai_khoan_nhan_db import _ql
from tests.services.test_tien_thuoc_cp1_db import tao_quay
from tests.services.test_tien_thuoc_cp2_db import _thu_pt

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _dau(pool: asyncpg.Pool, cot: str, id_: str) -> asyncpg.Record:
    rows = await pool.fetch(
        "SELECT co_so_id::text AS co_so, ca, tram, nguon, boi::text AS boi"
        f" FROM quay_lap_phieu WHERE {cot} = $1::uuid",
        id_,
    )
    assert len(rows) == 1, f"{cot}: phải đúng một dòng"
    return rows[0]


async def test_thu_va_hoan_deu_ghi_quay_luc_tao(pool: asyncpg.Pool) -> None:
    q = await tao_quay(pool)
    tm = await _thu_pt(q, "CASH")
    cid = str(tm["payment_cycle_id"])
    d = await _dau(pool, "payment_cycle_id", cid)
    assert d["co_so"] == q.thu_ngan.location_id
    assert d["boi"] == q.thu_ngan.staff_id
    assert d["ca"] in CAC_CA
    assert (d["nguon"] == "THEO_LICH_TRUC") == (d["tram"] is not None)

    ql = await _ql(q)
    dong = await pool.fetchval(
        "SELECT id::text FROM payment_bill_line WHERE payment_cycle_id = $1::uuid"
        " LIMIT 1",
        cid,
    )
    kq = await HoanTienService(pool).tao(
        identity=ql,
        payment_cycle_id=cid,
        visit_id=q.visit_id,
        kind="dich_vu",
        dong=[{"payment_bill_line_id": dong, "so_luong": 1}],
        method="CASH",
        reason="Khách đổi ý không khám",
    )
    h = await _dau(pool, "refund_id", str(kq["refund_id"]))
    assert h["co_so"] == ql.location_id and h["boi"] == ql.staff_id

    # Sổ chỉ thêm.
    for sql in (
        "UPDATE quay_lap_phieu SET ca = 'TOI' WHERE payment_cycle_id = $1::uuid",
        "DELETE FROM quay_lap_phieu WHERE payment_cycle_id = $1::uuid",
    ):
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await pool.execute(sql, cid)
