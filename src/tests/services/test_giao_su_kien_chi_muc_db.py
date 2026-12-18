"""Câu giành sự kiện không được quét cả bảng `event_delivery`.

Sự cố 13/12/2026: "Luật 2" (`NOT EXISTS ... status <> 'DONE'`) không khớp chỉ
mục nào nên Postgres quét cả bảng (434k dòng) cho mỗi ứng viên bị chặn — mỗi
lần giành ~3 giây, worker xả không kịp, bàn tư vấn/bàn khám không thấy khách.
Test dựng bảng đủ lớn + một chuỗi sự kiện bị chặn của cùng một đối tượng, rồi
kiểm kế hoạch chạy của chính câu worker dùng.
"""

from __future__ import annotations

import os
import uuid
from typing import Any

import asyncpg
import pytest
import pytest_asyncio

from clinicai.events.worker import _NHAN_MOT_DONG

CLINIC = "a0000000-0000-4000-8000-000000000001"
BEN_NHAN = "thu_chi_muc_luat_2"

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def pool() -> Any:
    url = os.environ.get("DATABASE_URL") or ""
    if not url:
        pytest.skip("cần DATABASE_URL_TEST trỏ tới database dùng một lần")
    dsn = url.replace("postgresql+asyncpg://", "postgresql://", 1)
    p = await asyncpg.create_pool(dsn=dsn, min_size=1, max_size=2)
    yield p
    await p.close()


_DUNG_DU_LIEU = """
WITH su_kien AS (
    INSERT INTO domain_event (event_type, clinic_id, aggregate_type, aggregate_id,
                              aggregate_version, source_module, actor_type)
    SELECT 'thu.chi_muc', $1::uuid, 'thu', gen_random_uuid(), 1, 'thu', 'SYSTEM'
    FROM generate_series(1, 40000)
    RETURNING event_id, aggregate_id
)
INSERT INTO event_delivery (event_id, consumer, clinic_id, aggregate_id,
                            aggregate_version, status, processed_at)
SELECT event_id, $2, $1::uuid, aggregate_id, 1, 'DONE', now() FROM su_kien
"""

# Một đối tượng có 30 sự kiện chờ: chỉ bản 1 được làm, 29 bản sau bị Luật 2 chặn.
_CHUOI_BI_CHAN = """
WITH su_kien AS (
    INSERT INTO domain_event (event_type, clinic_id, aggregate_type, aggregate_id,
                              aggregate_version, source_module, actor_type)
    SELECT 'thu.chi_muc', $1::uuid, 'thu', $3::uuid, v, 'thu', 'SYSTEM'
    FROM generate_series(1, 30) v
    RETURNING event_id, aggregate_version
)
INSERT INTO event_delivery (event_id, consumer, clinic_id, aggregate_id,
                            aggregate_version, status, next_attempt_at)
SELECT event_id, $2, $1::uuid, $3::uuid, aggregate_version, 'PENDING',
       now() - make_interval(secs => 100 - aggregate_version)
FROM su_kien
"""


async def test_luat_2_dung_chi_muc_khong_quet_ca_bang(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as conn:
        tx = conn.transaction()
        await tx.start()
        try:
            await conn.execute(_DUNG_DU_LIEU, CLINIC, BEN_NHAN)
            await conn.execute(_CHUOI_BI_CHAN, CLINIC, BEN_NHAN, str(uuid.uuid4()))
            await conn.execute("ANALYZE event_delivery")
            dong = await conn.fetch("EXPLAIN " + _NHAN_MOT_DONG, BEN_NHAN, "thu", 30.0)
            ke_hoach = "\n".join(r[0] for r in dong)
        finally:
            await tx.rollback()

    assert "Seq Scan on event_delivery" not in ke_hoach, ke_hoach
    assert "ix_event_delivery_chua_xong" in ke_hoach, ke_hoach
