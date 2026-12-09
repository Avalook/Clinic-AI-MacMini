"""Sổ sửa số sau cùng `kiem_ke_sua_so` — lịch sử trước 09/12/2026.

Màn / cửa "Sửa số" đã xoá cùng tab Báo cáo kho, nhưng dòng cũ trong sổ vẫn còn:
phiếu có dòng ấy không hoàn tác được (409 câu tiếng Việt, không 500), và sổ chỉ
thêm (trigger `kiem_ke_sua_so_chi_them` — luật 4). Tách khỏi
`test_kho_quay_that_db.py` vì tệp đó đã quá trần kích thước.
"""

from __future__ import annotations

# ruff: noqa: F811 — fixture q / co được import.
import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.services import kiem_ke_ca_service as kk
from tests.services.test_kho_quay_db import Co, _hang, co  # noqa: F401
from tests.services.test_kho_quay_that_db import _chot, _dem, _mo, _thuoc_ton
from tests.services.test_tien_thuoc_cp1_db import q  # noqa: F401

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def test_so_sua_so_cu_chan_hoan_tac_va_chi_them(co: Co) -> None:
    drug, lo = await _thuoc_ton(co, 10)
    pid = await _mo(co, "CUOI", "SANG")
    await _dem(co, pid, drug, 8)
    await _chot(co, pid)
    dong_id = await co.q.pool.fetchval(
        "SELECT id::text FROM kiem_ke_ca_dong WHERE kiem_ke_ca_id = $1::uuid", pid
    )
    await co.q.pool.execute(
        "INSERT INTO kiem_ke_sua_so (clinic_id, location_id, nguon, dong_id, so_cu,"
        " so_moi, ly_do, sua_boi) VALUES ($1::uuid, $2::uuid, 'CA', $3::uuid, 8, 9,"
        " 'Dữ liệu cũ', $4::uuid)",
        co.ds.clinic_id,
        co.loc,
        dong_id,
        co.ds.staff_id,
    )
    with pytest.raises(ConflictError, match="không hoàn tác được"):
        await kk.hoan_tac_dieu_chinh(co.q.pool, identity=co.ds, phieu_id=pid)
    with pytest.raises(asyncpg.PostgresError, match="chỉ thêm"):
        await co.q.pool.execute(
            "UPDATE kiem_ke_sua_so SET so_moi = 1 WHERE dong_id = $1::uuid", dong_id
        )
    assert (await _hang(co, lo))["quantity_on_hand"] == 8
