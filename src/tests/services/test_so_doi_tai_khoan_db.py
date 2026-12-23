"""Sổ đổi tài khoản nhận (tài chính 1c), database thật.

Hai lệnh thật đổi ``payment_cycle.tai_khoan_nhan_id``: "Đổi tài khoản" và "Đổi hình
thức sang CK có gắn tài khoản". Trigger ghi một dòng sổ mỗi lần; dòng tiền giữ
tài khoản LÚC thu, ngày đổi có cặp ra/vào; sổ chỉ thêm.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import asyncpg
import pytest

from clinicai.services.doi_hinh_thuc_service import DoiHinhThucService
from clinicai.services.tai_chinh.doc.dong_tien import su_viec_tien
from clinicai.services.tai_khoan_nhan_service import TaiKhoanNhanService
from tests.services.test_luot_kham_service_db import CLINIC
from tests.services.test_tai_khoan_nhan_db import _co_so, _ql, _them, _thu_ck
from tests.services.test_tien_thuoc_cp1_db import tao_quay
from tests.services.test_tien_thuoc_cp2_db import _thu_pt, _xm

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _gio(pool: asyncpg.Pool) -> datetime:
    return await pool.fetchval("SELECT clock_timestamp()")  # type: ignore[no-any-return]


async def _tien(
    pool: asyncpg.Pool, cid: str, tu: datetime, den: datetime
) -> dict[tuple[str, str | None, str | None], int]:
    async with pool.acquire() as conn:
        ds = await su_viec_tien(conn, clinic_id=CLINIC, tu=tu, den=den)
    o: dict[tuple[str, str | None, str | None], int] = {}
    for s in ds:
        if s.payment_cycle_id == cid:
            k = (s.loai, s.hinh_thuc, s.tai_khoan_id)
            o[k] = o.get(k, 0) + s.so_tien
    return o


async def _so(pool: asyncpg.Pool, cid: str) -> list[tuple[str | None, str | None]]:
    rows = await pool.fetch(
        "SELECT tai_khoan_cu::text AS cu, tai_khoan_moi::text AS moi"
        " FROM payment_cycle_doi_tai_khoan WHERE cycle_id = $1::uuid ORDER BY id",
        cid,
    )
    return [(r["cu"], r["moi"]) for r in rows]


async def test_doi_tai_khoan_ghi_so_va_ngay_thu_giu_tai_khoan_cu(
    pool: asyncpg.Pool,
) -> None:
    q = await tao_quay(pool)
    ql = await _ql(q)
    loc = await _co_so(q)
    a = await _them(q, ql, "A", loc=loc, md=True)
    b = await _them(q, ql, "B", loc=loc)
    cid = await _thu_ck(q)
    await _xm(q, cid, "")
    tu = await pool.fetchval(
        "SELECT paid_at FROM payment_cycle WHERE payment_cycle_id = $1::uuid", cid
    ) - timedelta(seconds=1)
    m1 = await _gio(pool)
    await TaiKhoanNhanService(pool).doi_cho_lan_thu(
        identity=q.thu_ngan, payment_cycle_id=cid, tai_khoan_id=b, ly_do="Bấm nhầm"
    )
    m2 = await _gio(pool)
    assert await _so(pool, cid) == [(a, b)]
    # Mở lại "ngày thu" sau khi đã đổi: tiền vẫn ở A.
    assert await _tien(pool, cid, tu, m1) == {("THU", "TRANSFER", a): 150_000}
    assert await _tien(pool, cid, m1, m2) == {
        ("DOI_TAI_KHOAN", "TRANSFER", a): -150_000,
        ("DOI_TAI_KHOAN", "TRANSFER", b): 150_000,
    }
    # Đổi lại A: thêm dòng, không sửa dòng cũ.
    await TaiKhoanNhanService(pool).doi_cho_lan_thu(
        identity=q.thu_ngan, payment_cycle_id=cid, tai_khoan_id=a
    )
    assert await _so(pool, cid) == [(a, b), (b, a)]
    assert await _tien(pool, cid, tu, m1) == {("THU", "TRANSFER", a): 150_000}

    # Sổ chỉ thêm — Postgres chặn sửa / xoá.
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await pool.execute(
            "UPDATE payment_cycle_doi_tai_khoan SET tai_khoan_moi = NULL"
            " WHERE cycle_id = $1::uuid",
            cid,
        )
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await pool.execute(
            "DELETE FROM payment_cycle_doi_tai_khoan WHERE cycle_id = $1::uuid", cid
        )


async def test_doi_sang_ck_gan_tai_khoan_mot_lan_doi(pool: asyncpg.Pool) -> None:
    """Đổi TM → CK (gắn mặc định) cùng giao dịch: sổ một dòng (chưa gắn → A); dòng
    tiền chỉ một lần dời TM → CK vào A, không có khoản âm cho "chưa gắn"."""
    q = await tao_quay(pool)
    ql = await _ql(q)
    a = await _them(q, ql, "A", loc=await _co_so(q), md=True)
    tm = await _thu_pt(q, "CASH")
    cid = str(tm["payment_cycle_id"])
    m1 = await _gio(pool)
    await DoiHinhThucService(pool).doi(
        identity=q.thu_ngan, payment_cycle_id=cid, hinh_thuc="TRANSFER"
    )
    m2 = await _gio(pool)
    assert await _so(pool, cid) == [(None, a)]
    tien = await _tien(pool, cid, m1, m2)
    so = int(
        await pool.fetchval(
            "SELECT amount FROM payment_cycle WHERE payment_cycle_id = $1::uuid", cid
        )
    )
    assert so > 0
    assert tien == {
        ("DOI_HINH_THUC", "CASH", None): -so,
        ("DOI_HINH_THUC", "TRANSFER", a): so,
    }
