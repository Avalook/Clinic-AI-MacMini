"""Lỗi tìm thấy ở lượt soát thứ hai trước PR chung (23/12/2026).

scripts/test-nhanh.sh src/tests/services/test_tai_chinh_soat_lan_hai_db.py
"""

# ruff: noqa: F811 — fixture pool được import từ bộ test đang có.

from __future__ import annotations

import asyncio

import asyncpg
import pytest

from clinicai.events.catalogue import SO_NGHIA_VU
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.tai_chinh.doc.no_va_vi import no_va_vi
from clinicai.services.tai_chinh.ghi.xu_ly_no import hoan_vi
from clinicai.services.tai_chinh.nghia_vu import khoa_khach
from tests.chay_nguoi_dua_tin import chay_ben_nhan
from tests.services.test_bu_no_cung_luot_db import _bo
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_mo_phong_dong_tien_db import _thu
from tests.services.test_tai_chinh_kb_dich_vu_db import _ca, _luot
from tests.services.test_tra_bang_vi_db import _luot_moi, _tra_vi, _vi
from tests.services.test_xu_ly_no_db import _quan_ly

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000


async def _worker_dang_cho_khoa(pool: asyncpg.Pool) -> bool:
    return bool(
        await pool.fetchval(
            "SELECT EXISTS (SELECT 1 FROM pg_stat_activity"
            " WHERE datname = current_database() AND wait_event_type = 'Lock')"
        )
    )


async def test_nguoi_ghi_so_khong_khoa_cheo_voi_quay(pool: asyncpg.Pool) -> None:
    """Quầy giữ lượt rồi mới khoá ví của khách; đúng lúc ấy bên ghi sổ xử lý việc của
    chính khách đó. Hai bên cùng xong, không bên nào bị Postgres huỷ vì khoá chéo."""
    ca, ma = await _ca(pool, a=300)
    v, _, so = await _luot(pool, ca, ma, "nghia_vu")
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    await _thu(pool, ca, v)
    async with pool.acquire() as quay:
        async with quay.transaction():
            await quay.fetchval(
                "SELECT 1 FROM visit WHERE visit_id = $1::uuid FOR UPDATE", v
            )
            ghi_so = asyncio.create_task(chay_ben_nhan(pool, SO_NGHIA_VU))
            for _ in range(500):  # tới khi bên ghi sổ xong hoặc phải đợi quầy
                xong, _con = await asyncio.wait({ghi_so}, timeout=0.02)
                if xong or await _worker_dang_cho_khoa(pool):
                    break
            else:
                pytest.fail("bên ghi sổ không xong cũng không đợi khoá")
            await khoa_khach(quay, CLINIC, so.pid)
    await ghi_so
    giao = await pool.fetch(
        "SELECT d.status, d.last_error FROM event_delivery d"
        "  JOIN domain_event e ON e.event_id = d.event_id"
        " WHERE d.consumer = $1 AND e.payload ->> 'visit_id' = $2",
        SO_NGHIA_VU,
        v,
    )
    assert giao
    assert {(r["status"], r["last_error"]) for r in giao} == {("DONE", None)}


async def test_nut_hoan_ghi_dung_so_se_hoan(pool: asyncpg.Pool) -> None:
    """Bỏ a 200k để tiền ở ví, rồi bỏ b 300k: lần bỏ sau thừa thêm 300k, nhưng nút Hoàn
    hoàn cả 500k của lượt → máy chủ phải báo đúng 500k."""
    ca, ma = await _ca(pool, a=200, b=300)
    v, o, so = await _luot(pool, ca, ma, "nghia_vu")
    await _thu(pool, ca, v)
    assert (await _bo(pool, ca, o["a"]))["hoan_duoc"] == {"CASH": 200 * K}
    kq = await _bo(pool, ca, o["b"])
    assert kq["tien_thua"] == 300 * K
    assert kq["hoan_duoc"] == {"CASH": 500 * K}
    await HoanTienService(pool).hoan_tien_thua(
        identity=ca.thu_ngan, visit_id=v, method="CASH"
    )
    assert await pool.fetchval(
        "SELECT sum(amount)::int FROM payment_refund WHERE visit_id = $1::uuid", v
    ) == sum(kq["hoan_duoc"].values())
    assert await _vi(pool, so.pid) == 0


async def test_hoan_mot_phan_khong_doi_cho_vi_giua_cac_luot(
    pool: asyncpg.Pool,
) -> None:
    """Lượt 1 dư 300k, lượt 2 dư 200k, tiêu 250k → lượt 1 còn 50k. Hoàn 20k của lượt 1:
    lượt 1 còn 30k, lượt 2 vẫn 200k (trước đây lượt 1 thành "mới hơn", số nhảy chỗ)."""
    ca, ma = await _ca(pool, a=300, b=200, c=250)
    v1, o1, so = await _luot(pool, ca, {"a": ma["a"]}, "nghia_vu")
    await _thu(pool, ca, v1)
    await _bo(pool, ca, o1["a"])
    v2, b = await _luot_moi(pool, ca, so.pid, ma["b"])
    await _thu(pool, ca, v2)
    await _bo(pool, ca, b)
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    v3, _ = await _luot_moi(pool, ca, so.pid, ma["c"])
    await _tra_vi(pool, ca, v3)
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    ql = await _quan_ly(pool, ca)

    async def con_lai() -> dict[str, int]:
        ds = (await no_va_vi(pool, ql))["vi"]
        return {d["visit_id"]: d["con_lai"] for d in ds if d["khach_id"] == so.pid}

    assert await con_lai() == {v1: 50 * K, v2: 200 * K}
    await hoan_vi(
        pool,
        ql,
        visit_id=v1,
        ly_do="Khách xin lại một phần",
        method="CASH",
        so_tien=20 * K,
    )
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    assert await con_lai() == {v1: 30 * K, v2: 200 * K}
