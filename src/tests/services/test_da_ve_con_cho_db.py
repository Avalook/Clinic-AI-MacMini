"""Q4 — "Dịch vụ đã về còn chờ" ở Việc tồn (chặng 5, Tuyền chốt 22/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_da_ve_con_cho_db.py

Dịch vụ ĐÃ THU, khách về chưa làm: danh sách + [Làm đợt sau] (sự việc, hoàn tác được
bằng [Bỏ hẹn]) + [Khách không làm] (Q1). Bảng hoá đơn dùng CHUNG hàm đọc.
"""

from __future__ import annotations

import asyncio
from typing import Any

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.core.exceptions import SafetyGateError
from clinicai.permissions import cache
from clinicai.services.danh_sach_hoa_don_service import _chua_lam
from clinicai.services.hoan_tac_service import HoanTacService
from clinicai.services.tai_chinh.doc.da_ve_con_cho import da_ve_con_cho
from clinicai.services.tai_chinh.ghi.hen_lam_dot_sau import (
    bo_hen_lam_dot_sau,
    hen_lam_dot_sau,
)
from tests.services.test_check_in_lai_sau_hoan_tac_db import CLINIC, pool  # noqa: F401
from tests.services.test_mo_phong_dong_tien_db import _thu
from tests.services.test_tai_chinh_kb_dich_vu_db import _ca, _luot
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000


async def _ve_hom_qua(pool: asyncpg.Pool, visit: str) -> None:  # noqa: F811
    """Lượt mở từ hôm qua = đã về (``sql_luot_da_ve``)."""
    await pool.execute(
        "UPDATE visit SET created_at = created_at - interval '1 day'"
        " WHERE visit_id = $1::uuid",
        visit,
    )


async def _da_thu_da_ve(pool: asyncpg.Pool) -> tuple[Ca, str, dict[str, str]]:  # noqa: F811
    ca, ma = await _ca(pool, sa=500, xn=300)
    v, o, _so = await _luot(pool, ca, ma, "nghia_vu")
    await _thu(pool, ca, v)
    return ca, v, o


def _cua(ds: dict[str, Any], visit: str) -> dict[str, int]:
    return {d["order_id"]: d["so_tien"] for d in ds["dong"] if d["visit_id"] == visit}


async def test_chi_hien_khi_khach_da_ve(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, v, o = await _da_thu_da_ve(pool)
    assert _cua(await da_ve_con_cho(pool, ca.thu_ngan), v) == {}  # còn ở phòng khám
    await _ve_hom_qua(pool, v)
    ds = await da_ve_con_cho(pool, ca.thu_ngan)
    assert ds["co_quyen"] is True
    assert _cua(ds, v) == {o["sa"]: 500 * K, o["xn"]: 300 * K}
    dong = next(d for d in ds["dong"] if d["order_id"] == o["sa"])
    assert (dong["co_the_hen"], dong["co_the_bo"]) == (True, True)
    # Chưa phòng nào nhận: không có nút cụt, có câu vì sao (25/12/2026).
    assert dong["phong_href"] is None
    assert "Chưa phòng nào nhận" in dong["ly_do_khong_bam"]


async def test_hen_lam_dot_sau_roi_bo_hen(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, v, o = await _da_thu_da_ve(pool)
    await _ve_hom_qua(pool, v)
    kq = await hen_lam_dot_sau(
        pool, ca.thu_ngan, order_id=o["sa"], ghi_chu="Khách hẹn tuần sau"
    )
    ds = await da_ve_con_cho(pool, ca.thu_ngan)
    assert _cua(ds, v) == {o["xn"]: 300 * K}
    hen = [d for d in ds["da_hen"] if d["visit_id"] == v]
    assert [(d["order_id"], d["hen_ghi_chu"]) for d in hen] == [
        (o["sa"], "Khách hẹn tuần sau")
    ]
    assert (hen[0]["co_the_hen"], hen[0]["co_the_bo_hen"]) == (False, True)
    # Bấm lại dòng đã hẹn → 409 câu tiếng Việt, không 500.
    with pytest.raises(ConflictError, match="không còn ở danh sách"):
        await hen_lam_dot_sau(pool, ca.thu_ngan, order_id=o["sa"])
    # Bảng hoá đơn vẫn tính khoản ấy: tiền vẫn đang giữ cho khách.
    async with pool.acquire() as conn:
        tong, _ = await _chua_lam(conn, CLINIC, None, None, [v])
    assert tong[v]["tong"] == 800 * K
    await bo_hen_lam_dot_sau(pool, ca.thu_ngan, hen_id=kq["hen_id"], ly_do="Bấm nhầm")
    assert _cua(await da_ve_con_cho(pool, ca.thu_ngan), v) == {
        o["sa"]: 500 * K,
        o["xn"]: 300 * K,
    }
    with pytest.raises(ConflictError, match="đã được bỏ"):
        await bo_hen_lam_dot_sau(pool, ca.thu_ngan, hen_id=kq["hen_id"], ly_do="x")


async def test_hai_nguoi_cung_hen_mot_nguoi_thang(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Bất biến "một chỉ định một hẹn còn hiệu lực" ép ở Postgres (chỉ mục duy nhất
    một phần ``ux_hen_lam_dot_sau_con_hieu_luc``). Kiểm KẾT QUẢ: một thắng, một 409."""
    ca, v, o = await _da_thu_da_ve(pool)
    await _ve_hom_qua(pool, v)
    kq = await asyncio.gather(
        hen_lam_dot_sau(pool, ca.thu_ngan, order_id=o["sa"]),
        hen_lam_dot_sau(pool, ca.le_tan, order_id=o["sa"]),
        return_exceptions=True,
    )
    assert sorted(type(k).__name__ for k in kq) == ["ConflictError", "dict"]
    n = await pool.fetchval(
        "SELECT count(*) FROM hen_lam_dot_sau WHERE service_order_id = $1::uuid",
        o["sa"],
    )
    assert n == 1
    # Không xoá được dòng hẹn — chỉ đóng (trigger).
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await pool.execute(
            "DELETE FROM hen_lam_dot_sau WHERE service_order_id = $1::uuid", o["sa"]
        )


async def test_khach_khong_lam_thi_roi_danh_sach(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, v, o = await _da_thu_da_ve(pool)
    await _ve_hom_qua(pool, v)
    await HoanTacService(pool).huy_chi_dinh(
        order_id=o["sa"], identity=ca.thu_ngan, xac_nhan=True, ly_do="Khách không làm"
    )
    assert _cua(await da_ve_con_cho(pool, ca.thu_ngan), v) == {o["xn"]: 300 * K}


async def test_khong_quyen_thi_chan(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, v, o = await _da_thu_da_ve(pool)
    await _ve_hom_qua(pool, v)
    ai = ca.le_tan
    await pool.execute(
        "UPDATE capability_grant SET revoked_at = now(), revoked_by = staff_id"
        " WHERE clinic_id = $1::uuid AND staff_id = $2::uuid AND revoked_at IS NULL"
        "   AND capability IN ('clinical.order.place', 'payment.service.collect')",
        ai.clinic_id,
        ai.staff_id,
    )
    cache.quen(ai.clinic_id, ai.staff_id)
    ds = await da_ve_con_cho(pool, ai)
    assert ds["co_quyen"] is False
    assert all(not d["co_the_hen"] and not d["co_the_bo"] for d in ds["dong"])
    with pytest.raises(SafetyGateError):
        await hen_lam_dot_sau(pool, ai, order_id=o["sa"])


async def test_dau_vao_rac(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, _ma = await _ca(pool, sa=500)
    for rac in ("abc", 12, "", None):
        assert "dong" in await da_ve_con_cho(pool, ca.thu_ngan, co_so=rac)
