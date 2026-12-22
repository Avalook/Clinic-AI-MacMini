"""Q1 — "Khách không làm dịch vụ này" ở quầy thu (chặng 5, Tuyền chốt 22/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_khach_khong_lam_db.py

Bấm nút = bỏ chỉ định (đường cũ), tiền đã thu tự vào VÍ khách. Mới: người THU TIỀN
dịch vụ (không có quyền chỉ định) bỏ được dòng ĐÃ THU và hoàn tác được; đặt lại một
dòng mà ví đã tiêu số ấy thì 409 (trước đây ví âm im lặng).
"""

from __future__ import annotations

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.core.exceptions import SafetyGateError
from clinicai.permissions import cache
from clinicai.permissions.can import can
from clinicai.services.hoan_tac_service import HoanTacService
from clinicai.services.so_sua_chi_dinh_service import SoSuaChiDinhService
from clinicai.services.tai_chinh.ghi.khach_khong_lam import dong_da_thu_cua_luot
from tests.services.test_check_in_lai_sau_hoan_tac_db import pool  # noqa: F401
from tests.services.test_mo_phong_dong_tien_db import _thu
from tests.services.test_tai_chinh_kb_dich_vu_db import _ca as _ca_goc
from tests.services.test_tai_chinh_kb_dich_vu_db import _luot
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca
from tests.services.test_tra_bang_vi_db import _luot_moi, _tra_vi, _vi
from tests.tai_chinh_kb import THEO_LOP, Ngay

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000


async def _ca(pool: asyncpg.Pool, **gia: int) -> tuple[Ca, dict[str, str]]:  # noqa: F811
    """Như ``_ca`` của KB nhưng ``thu_ngan`` là người thu tiền đã bị quản lý THU
    quyền chỉ định — preset thu ngân có sẵn quyền ấy nên không đo được luật mới."""
    ca, ma = await _ca_goc(pool, **gia)
    tn = ca.thu_ngan
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE capability_grant SET revoked_at = now(), revoked_by = staff_id"
            " WHERE clinic_id = $1::uuid AND staff_id = $2::uuid"
            "   AND capability = 'clinical.order.place' AND revoked_at IS NULL",
            tn.clinic_id,
            tn.staff_id,
        )
        cache.quen(tn.clinic_id, tn.staff_id)
        assert not await can(conn, tn, "clinical.order.place")
        assert await can(conn, tn, "payment.service.collect")
    return ca, ma


async def _khong_lam(pool: asyncpg.Pool, ca: Ca, order: str) -> dict[str, object]:  # noqa: F811
    return await HoanTacService(pool).huy_chi_dinh(
        order_id=order, identity=ca.thu_ngan, xac_nhan=True, ly_do="Khách không làm"
    )


async def _hoan_tac(pool: asyncpg.Pool, ca: Ca, so_id: object) -> dict[str, object]:  # noqa: F811
    return await SoSuaChiDinhService(pool).hoan_tac(
        so_id=str(so_id), identity=ca.thu_ngan, ly_do="Bấm nhầm"
    )


@THEO_LOP
async def test_quay_bo_dong_da_thu_tien_vao_vi(pool: asyncpg.Pool, lop: str) -> None:  # noqa: F811
    """Trả 500k + 300k; khách không làm siêu âm 500k → ví 500k, doanh thu chỉ 300k
    khi dịch vụ kia làm xong (ở đây chưa làm: 0). Sổ ba khối cân."""
    ca, ma = await _ca(pool, sa=500, xn=300)
    v, o, so = await _luot(pool, ca, ma, lop)
    await _thu(pool, ca, v)
    ds = await dong_da_thu_cua_luot(pool, ca.thu_ngan, v)
    assert ds["co_quyen"] is True
    assert {(d["order_id"], d["so_tien"], d["duoc"]) for d in ds["dong"]} == {
        (o["sa"], 500 * K, True),
        (o["xn"], 300 * K, True),
    }
    kq = await _khong_lam(pool, ca, o["sa"])
    assert kq["tien_thua"] == 500 * K
    assert await _vi(pool, so.pid) == 500 * K
    ds = await dong_da_thu_cua_luot(pool, ca.thu_ngan, v)
    assert [d["order_id"] for d in ds["dong"]] == [o["xn"]]
    await so.het_ngay(Ngay(tien=800, vi=500, nt=300))
    await so.ket_thuc()


async def test_quay_khong_bo_duoc_dong_chua_thu(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Chưa thu: bỏ là việc lâm sàng — vẫn chỉ người có quyền chỉ định."""
    ca, ma = await _ca(pool, sa=500)
    v, o, _so = await _luot(pool, ca, ma, "nghia_vu")
    assert (await dong_da_thu_cua_luot(pool, ca.thu_ngan, v))["dong"] == []
    with pytest.raises(SafetyGateError, match="không có quyền chỉ định"):
        await _khong_lam(pool, ca, o["sa"])


async def test_quay_hoan_tac_duoc_viec_minh_vua_bam(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, ma = await _ca(pool, sa=500)
    v, o, so = await _luot(pool, ca, ma, "nghia_vu")
    await _thu(pool, ca, v)
    kq = await _khong_lam(pool, ca, o["sa"])
    await _hoan_tac(pool, ca, kq["so_sua_id"])
    assert await _vi(pool, so.pid) == 0
    trang_thai = await pool.fetchval(
        "SELECT exec_status FROM service_order WHERE id = $1::uuid", o["sa"]
    )
    assert trang_thai != "cancelled"


async def test_dat_lai_khi_vi_da_tieu_thi_409(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Ví 500k từ dòng bỏ đã trả lượt sau 400k. Đặt lại dòng bỏ thì ví −400k → chặn,
    không ghi gì (dòng vẫn bỏ, ví còn 100k)."""
    ca, ma = await _ca(pool, sa=500, sb=400)
    v1, o, so = await _luot(pool, ca, {"sa": ma["sa"]}, "nghia_vu")
    await _thu(pool, ca, v1)
    kq = await _khong_lam(pool, ca, o["sa"])
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["sb"])
    await _tra_vi(pool, ca, v2)
    with pytest.raises(ConflictError, match="ví của khách sẽ âm 400.000đ"):
        await _hoan_tac(pool, ca, kq["so_sua_id"])
    assert await _vi(pool, so.pid) == 100 * K
    trang_thai = await pool.fetchval(
        "SELECT exec_status FROM service_order WHERE id = $1::uuid", o["sa"]
    )
    assert trang_thai == "cancelled"


async def test_luot_rac_tra_rong(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, _ma = await _ca(pool, sa=500)
    for rac in ("", "abc", None, 12):
        assert (await dong_da_thu_cua_luot(pool, ca.thu_ngan, rac))["dong"] == []
