"""Màn Check-out tính nợ cho CẢ DANH SÁCH một lần (25/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_no_khi_ve_lo_db.py

Trước: ~15 câu SQL mỗi khách (67 khách = 1.008 câu, 1,7 giây). Hai điều phải giữ:
tính gộp ra ĐÚNG như tính từng khách (không lẫn tiền người này sang người kia), và số
câu SQL không tăng theo số khách.
"""

from __future__ import annotations

from typing import Any

import asyncpg
import pytest

from clinicai.services.cong_no_service import CongNoService, no_khi_ve
from clinicai.services.hoan_tac_service import HoanTacService
from clinicai.services.no_khi_ve_lo import gan_trang_thai_tien, no_khi_ve_lo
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
