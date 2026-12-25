"""Màn Check-out tính nợ cho CẢ DANH SÁCH một lần (25/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_no_khi_ve_lo_db.py

Trước: ~15 câu SQL mỗi khách (67 khách = 1.008 câu, 1,7 giây). Hai điều phải giữ:
tính gộp ra ĐÚNG như tính từng khách (không lẫn tiền người này sang người kia), và số
câu SQL không tăng theo số khách.
"""

from __future__ import annotations

import uuid
from typing import Any

import asyncpg
import pytest

from clinicai.services.cong_no_service import CongNoService, no_khi_ve
from clinicai.services.hoan_tac_service import HoanTacService
from clinicai.services.no_khi_ve_lo import gan_trang_thai_tien, no_khi_ve_lo
from tests.lo_thu import cap_lo
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_mo_phong_dong_tien_db import (  # noqa: F401
    _lam_truoc_thu_sau,
    _lam_xong,
    _luot,
    _thu,
)
from tests.services.test_thu_tien_xep_phong_mang_sang_db import _dung

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _nam_khach(pool: asyncpg.Pool) -> dict[str, str]:  # noqa: F811
    """Năm khách, năm tình trạng tiền khác nhau, cùng một phòng khám."""
    ca = await _dung(pool)
    ra: dict[str, str] = {}

    ra["chua_lam"], _ = await _luot(pool, ca)

    ra["no"], o = await _luot(pool, ca)
    await _lam_xong(pool, ca, o)

    ra["du"], o = await _luot(pool, ca)
    await _thu(pool, ca, ra["du"])
    await _lam_xong(pool, ca, o)

    ra["ghi_no"], o = await _luot(pool, ca)
    await _lam_xong(pool, ca, o)
    await CongNoService(pool).ghi(
        identity=ca.le_tan, visit_id=ra["ghi_no"], ly_do="Quên ví"
    )

    ra["thua"], o = await _luot(pool, ca)
    await _thu(pool, ca, ra["thua"])
    await HoanTacService(pool).huy_chi_dinh(
        order_id=o, identity=ca.bac_si, xac_nhan=True, ly_do="Khách đổi ý"
    )
    return ra


async def test_tinh_gop_dung_nhu_tinh_tung_khach(pool: asyncpg.Pool) -> None:  # noqa: F811
    k = await _nam_khach(pool)
    async with pool.acquire() as conn:
        # Đã làm mà khách CHƯA chốt ở quầy: vẫn là nợ (đường `coi_nhu_chon`).
        await conn.execute(
            "UPDATE service_order SET selection_status = 'PENDING'"
            " WHERE visit_id = $1::uuid",
            k["no"],
        )
        gop = await no_khi_ve_lo(conn, clinic_id=CLINIC, visit_ids=list(k.values()))
        for ten, v in k.items():
            le = await no_khi_ve(conn, clinic_id=CLINIC, visit_id=v)
            assert gop[v].cho_api() == le.cho_api(), ten

    tong = {ten: gop[v].tong for ten, v in k.items()}
    assert tong == {
        "chua_lam": 0,
        "no": 300_000,
        "du": 0,
        "ghi_no": 300_000,
        "thua": 0,
    }
    assert gop[k["ghi_no"]].ghi_no is not None
    assert all(gop[v].ghi_no is None for ten, v in k.items() if ten != "ghi_no")


async def _ke_thuoc(
    pool: asyncpg.Pool,  # noqa: F811
    visit: str,
    *,
    gia: int,
    so: int,
    mua: int | None,
) -> None:
    """Một dòng đơn `so` viên giá `gia`; `mua` = số quầy đã ghi khách mua."""
    duoi = uuid.uuid4().hex[:8]
    thuoc = await pool.fetchval(
        "INSERT INTO drug_catalog (clinic_id, name_base, name_raw, unit_price)"
        " VALUES ($1::uuid, $2, $2, $3) RETURNING id::text",
        CLINIC,
        f"Thuốc thử {duoi}",
        gia,
    )
    await cap_lo(pool, thuoc)
    await pool.execute(
        "INSERT INTO prescription (clinic_id, source_ref, visit_id, clinic_patient_id,"
        " drug_name_raw, quantity, quantity_num, unit, drug_catalog_id, purchased_qty,"
        " drug_mapped_by, drug_mapped_at)"
        " SELECT $1::uuid, $2, v.visit_id, v.clinic_patient_id, $2, $3, $4, 'viên',"
        " $5::uuid, $6, (SELECT id FROM staff ORDER BY id LIMIT 1), now()"
        " FROM visit v WHERE v.visit_id = $7::uuid",
        CLINIC,
        f"test-rx-{duoi}",
        f"{so} viên",
        so,
        thuoc,
        mua,
        visit,
    )


async def test_tien_thuoc_khong_lan_giua_cac_khach(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca = await _dung(pool)
    a, _ = await _luot(pool, ca)
    b, _ = await _luot(pool, ca)
    chua_mua, _ = await _luot(pool, ca)
    khong_don, _ = await _luot(pool, ca)
    await _ke_thuoc(pool, a, gia=5_000, so=10, mua=10)
    await _ke_thuoc(pool, b, gia=7_000, so=3, mua=3)
    await _ke_thuoc(pool, chua_mua, gia=9_000, so=2, mua=None)
    luot = [a, b, chua_mua, khong_don]

    async with pool.acquire() as conn:
        ds = await gan_trang_thai_tien(
            conn,
            CLINIC,
            [
                {"visit_id": v, "has_drug": v != khong_don, "paid_drug": False}
                for v in luot
            ],
        )
        gop = await no_khi_ve_lo(conn, clinic_id=CLINIC, visit_ids=luot)
    assert [gop[v].tong for v in luot] == [50_000, 21_000, 0, 0]
    assert [d["no_khi_ve"]["tong"] for d in ds] == [50_000, 21_000, 0, 0]
    # Kê mà khách chưa mua: còn tiền thuốc trên hoá đơn, nhưng chưa phải nợ.
    assert [d["con_no_thuoc"] for d in ds] == [True, True, True, False]


async def test_man_check_out_dung_nguoi_dung_tien_va_so_cau_khong_tang(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    k = await _nam_khach(pool)
    dong: list[dict[str, Any]] = [
        {"visit_id": v, "has_drug": False, "paid_drug": False} for v in k.values()
    ]
    cau: list[str] = []
    async with pool.acquire() as conn:
        ghi = lambda r: cau.append(r.query)  # noqa: E731
        conn.add_query_logger(ghi)
        try:
            [mot] = await gan_trang_thai_tien(conn, CLINIC, dong[1:2])
            cau_mot = len(cau)
            cau.clear()
            ds = await gan_trang_thai_tien(conn, CLINIC, dong)
            cau_nam = len(cau)
            assert await gan_trang_thai_tien(conn, CLINIC, []) == []
            # Lịch hẹn chưa có lượt khám: không nợ gì, không ném.
            [trong] = await gan_trang_thai_tien(conn, CLINIC, [{"visit_id": None}])
        finally:
            conn.remove_query_logger(ghi)

    assert ds[1] == mot
    assert trong["con_no_dich_vu"] is False and "no_khi_ve" not in trong
    chan = {ten: d["no_khi_ve"]["chan"] for ten, d in zip(k, ds, strict=True)}
    assert chan == {
        "chua_lam": False,
        "no": True,
        "du": False,
        "ghi_no": False,
        "thua": True,  # hết nợ nhưng còn tiền phải trả lại khách
    }
    thua = ds[list(k).index("thua")]["no_khi_ve"]
    assert thua["chan_no"] is False and thua["tien_thua"]["tong"] == 300_000
    # Năm khách không tốn hơn một khách quá vài câu (câu chỉ chạy khi có tiền thừa…).
    assert cau_nam <= cau_mot + 4, (cau_mot, cau_nam)
