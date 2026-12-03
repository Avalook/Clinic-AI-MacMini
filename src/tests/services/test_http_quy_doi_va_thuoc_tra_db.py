"""Đường HTTP của việc quy đổi đơn vị (17/10/2026): rác → 4xx rõ (không 500).

    scripts/test-nhanh.sh src/tests/services/test_http_quy_doi_va_thuoc_tra_db.py

Ba test cũ về cửa "thuốc trả chờ kiểm" / "xử lý thuốc trả" đã xoá 03/12/2026 cùng cửa
đó (khách trả thuốc đổi sang phiếu HOAN, thuốc bán lại ngay). Tệp còn giữ test quy đổi
và các hàm dựng người dùng mà test khác import.
"""

# ruff: noqa: F811 — fixture q được import.
from __future__ import annotations

import dataclasses
import uuid
from collections.abc import AsyncIterator
from typing import Any

import asyncpg
import pytest
from httpx import ASGITransport, AsyncClient

from clinicai.api.identity import ClinicRole, StaffIdentity, get_current_identity
from clinicai.core.database import get_db_pool
from clinicai.main import app
from tests.services.test_luot_kham_service_db import CLINIC
from tests.services.test_tien_thuoc_cp1_db import Quay, q  # noqa: F401
from tests.services.test_tien_thuoc_cp5_db import _da_thu_giao

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

API = "/api/v1/pharmacy"


@pytest.fixture(autouse=True)
def _bat_kho_thuoc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "1")


async def _khong_quyen(pool: asyncpg.Pool) -> StaffIdentity:
    """Người đăng nhập hợp lệ nhưng KHÔNG được cấp khối nào (không preset)."""
    loc = await pool.fetchval(
        "SELECT id::text FROM clinic_location WHERE clinic_id=$1::uuid"
        " AND is_active ORDER BY id LIMIT 1",
        CLINIC,
    )
    sid = await pool.fetchval(
        "INSERT INTO staff (full_name, primary_department, primary_location_id,"
        " is_active) VALUES ($1, 'DOCTOR', $2::uuid, true) RETURNING id::text",
        f"Không quyền {uuid.uuid4().hex[:6]}",
        loc,
    )
    return StaffIdentity(
        staff_id=sid,
        auth_user_id=str(uuid.uuid4()),
        full_name="Không quyền",
        department="DOCTOR",
        role=ClinicRole.DOCTOR,
        clinic_id=CLINIC,
        location_id=loc,
        location_name="Cơ sở test",
    )


async def _chi_xem_kho(pool: asyncpg.Pool, location_id: str) -> StaffIdentity:
    """Được cấp ĐÚNG khối `xem_nha_thuoc` (pharmacy.view), không có `nha_thuoc`
    (pharmacy.dispense) — vai mà các tài khoản mẫu không có (cùng fixture
    supabase/fixtures/tai_khoan_chi_xem_kho.sql)."""
    ai = dataclasses.replace(await _khong_quyen(pool), location_id=location_id)
    await pool.execute(
        "INSERT INTO capability_grant (clinic_id, staff_id, capability, scope_type,"
        " tu_khoi, ly_do) SELECT $1::uuid, $2::uuid, c.ma, 'CLINIC', 'xem_nha_thuoc',"
        " 'test chỉ xem' FROM capability c WHERE c.work_pack = 'xem_nha_thuoc'",
        CLINIC,
        ai.staff_id,
    )
    return ai


def _dat_nguoi(pool: asyncpg.Pool, ai: StaffIdentity) -> None:
    async def _pool() -> AsyncIterator[asyncpg.Pool]:
        yield pool

    app.dependency_overrides[get_db_pool] = _pool
    app.dependency_overrides[get_current_identity] = lambda: ai


def _bo_ghi_de() -> None:
    app.dependency_overrides.pop(get_db_pool, None)
    app.dependency_overrides.pop(get_current_identity, None)


async def test_xem_truoc_quy_doi_qua_http_rac_khong_500(q: Quay) -> None:
    _, lo, _ = await _da_thu_giao(q, 5)
    thuoc = await q.pool.fetchval(
        "SELECT drug_catalog_id::text FROM drug_batch WHERE id = $1::uuid", lo
    )
    await q.pool.execute(
        "UPDATE drug_catalog SET don_vi_ban = 'viên' WHERE id = $1::uuid", thuoc
    )
    # Nhập chỉ theo đơn vị đã khai (PR C 26/11): khai "hộp" chỉ để nhập.
    await q.pool.execute(
        "INSERT INTO thuoc_quy_doi (clinic_id, drug_catalog_id, don_vi, he_so,"
        " dang_ban) VALUES ($1::uuid, $2::uuid, 'hộp', 10, false)",
        CLINIC,
        thuoc,
    )
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as c:
            _dat_nguoi(q.pool, q.duoc_si)
            ok = await c.get(
                f"{API}/quy-doi",
                params={
                    "drug_catalog_id": thuoc,
                    "unit": "hộp",
                    "he_so": "10",
                    "so_luong": "6",
                },
            )
            assert ok.status_code == 200, ok.text
            j: dict[str, Any] = ok.json()
            assert j["can_doi"] is True and float(j["so_luong_quy_doi"]) == 60
            # Số lượng rác → vẫn 200, không có dòng "= N"; hệ số rác → 422 câu rõ.
            r = await c.get(
                f"{API}/quy-doi",
                params={
                    "drug_catalog_id": thuoc,
                    "unit": "hộp",
                    "he_so": "10",
                    "so_luong": "x",
                },
            )
            assert r.status_code == 200 and r.json()["so_luong_quy_doi"] is None
            for he in ("abc", "-5", "0", "1e12", "99999"):
                r = await c.get(
                    f"{API}/quy-doi",
                    params={"drug_catalog_id": thuoc, "unit": "hộp", "he_so": he},
                )
                assert r.status_code == 422, he
                assert r.json()["message"], he
            # id không phải uuid → 422, không 500.
            r = await c.get(f"{API}/quy-doi", params={"drug_catalog_id": "x"})
            assert r.status_code == 422
    finally:
        _bo_ghi_de()
