"""Giờ ca theo ngày (tài chính 1c), database thật.

Quản lý đổi giờ ca hôm nay: báo cáo / chốt / kiểm kê ca của NGÀY CŨ vẫn cắt theo
giờ cũ; hôm nay theo giờ mới. Chưa từng sửa thì đọc ``clinic.settings`` như trước.
Ngày đã qua không sửa được. Dùng phòng khám riêng để không lẫn bài khác.
"""

from __future__ import annotations

import json
import uuid
from datetime import date, timedelta
from typing import Any

import asyncpg
import pytest

from clinicai.core.clock import hom_nay_vn
from clinicai.services.bao_cao_cuoi_ngay_service import khung_ca
from clinicai.services.gio_ca_theo_ngay import luu_gio_ca, settings_ca_ngay

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


def _ca(sang: str, chieu: str, toi: str) -> dict[str, Any]:
    return {
        "SANG": {"bat_dau": sang, "ket_thuc": chieu},
        "CHIEU": {"bat_dau": chieu, "ket_thuc": toi},
        "TOI": {"bat_dau": toi, "ket_thuc": "23:00"},
    }


CU = _ca("07:00", "12:00", "17:00")
MOI = _ca("08:00", "13:00", "18:00")


async def _pk(pool: asyncpg.Pool) -> str:
    return str(
        await pool.fetchval(
            "INSERT INTO clinic (code, name, settings) VALUES ($1, 'PK giờ ca',"
            " jsonb_build_object('ca_lam_viec', $2::jsonb)) RETURNING id::text",
            f"GIO-CA-{uuid.uuid4().hex[:8]}",
            json.dumps(CU),
        )
    )


async def _chieu_bat_dau(pool: asyncpg.Pool, pk: str, ngay: date) -> str:
    async with pool.acquire() as conn:
        khung = khung_ca(ngay, "CHIEU", await settings_ca_ngay(conn, pk, ngay))
    assert khung is not None
    return khung[0].strftime("%H:%M")


async def _luu(pool: asyncpg.Pool, pk: str, ca: dict[str, Any]) -> None:
    async with pool.acquire() as conn, conn.transaction():
        await luu_gio_ca(conn, pk, ca, None)


async def test_doi_gio_ca_hom_nay_ngay_cu_giu_gio_cu(pool: asyncpg.Pool) -> None:
    pk = await _pk(pool)
    hom_nay = hom_nay_vn()
    hom_qua = hom_nay - timedelta(days=1)
    # Chưa từng sửa: đọc clinic.settings — đúng hành vi cũ.
    assert await _chieu_bat_dau(pool, pk, hom_qua) == "12:00"

    await _luu(pool, pk, MOI)
    assert await _chieu_bat_dau(pool, pk, hom_qua) == "12:00"
    assert await _chieu_bat_dau(pool, pk, hom_nay) == "13:00"
    # Màn "bây giờ" (đặt lịch, điều hướng) đọc clinic.settings: cũng là giờ mới.
    hien_tai = await pool.fetchval(
        "SELECT settings -> 'ca_lam_viec' FROM clinic WHERE id = $1::uuid", pk
    )
    assert json.loads(hien_tai) == MOI

    # Sửa lần hai cùng ngày: thay dòng hôm nay, không thêm dòng; ngày cũ vẫn cũ.
    await _luu(pool, pk, _ca("09:00", "14:00", "18:30"))
    assert await _chieu_bat_dau(pool, pk, hom_nay) == "14:00"
    assert await _chieu_bat_dau(pool, pk, hom_qua) == "12:00"
    dong = await pool.fetch(
        "SELECT tu_ngay FROM gio_ca_hieu_luc WHERE clinic_id = $1::uuid"
        " ORDER BY tu_ngay",
        pk,
    )
    assert [r["tu_ngay"] for r in dong] == [date(2000, 1, 1), hom_nay]


async def test_ngay_da_qua_khong_sua_duoc(pool: asyncpg.Pool) -> None:
    pk = await _pk(pool)
    await _luu(pool, pk, MOI)
    for sql in (
        "UPDATE gio_ca_hieu_luc SET ca_lam_viec = NULL"
        " WHERE clinic_id = $1::uuid AND tu_ngay = DATE '2000-01-01'",
        "DELETE FROM gio_ca_hieu_luc"
        " WHERE clinic_id = $1::uuid AND tu_ngay = DATE '2000-01-01'",
    ):
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await pool.execute(sql, pk)


async def test_ngay_rong_doc_gio_hien_tai_khong_nem(pool: asyncpg.Pool) -> None:
    pk = await _pk(pool)
    await _luu(pool, pk, MOI)
    async with pool.acquire() as conn:
        khung = khung_ca(hom_nay_vn(), "CHIEU", await settings_ca_ngay(conn, pk, None))
    assert khung is not None and khung[0].strftime("%H:%M") == "13:00"
