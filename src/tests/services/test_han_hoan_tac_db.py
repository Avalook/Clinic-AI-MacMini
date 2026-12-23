"""M7 — "Hoàn tác lần thu" chỉ được khi ca của lần thu CHƯA CHỐT (Tuyền 22/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_han_hoan_tac_db.py

Thay luật 01/10 "mọi lần thu hoàn tác được". Ca đã chốt thì trả tiền đi đường Hoàn
tiền / "Khách không làm dịch vụ này". Mỗi bài dùng cơ sở riêng như bài chốt ca.
"""

from __future__ import annotations

from dataclasses import replace

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.core.clock import now_vn
from clinicai.services.cashier_board_service import CashierBoardService
from clinicai.services.chot_so_ca_service import ChotSoCaService
from clinicai.services.payment_service import PaymentService
from clinicai.services.tai_chinh.ghi.han_hoan_tac import CAU_QUA_CA, lan_thu_qua_ca
from tests.services.test_check_in_lai_sau_hoan_tac_db import pool  # noqa: F401
from tests.services.test_chot_so_ca_db import _ca_bay_gio, _co_so_rieng, _ql
from tests.services.test_mo_phong_dong_tien_db import (  # noqa: F401
    _lam_truoc_thu_sau,
    _lan_thu,
    _luot,
    _thu,
)
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca, _dung

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _o_co_so(pool: asyncpg.Pool, ca: Ca, cs: str, method: str = "CASH") -> str:  # noqa: F811
    v, _o = await _luot(pool, ca)
    await pool.execute(
        "UPDATE visit SET location_id = $2::uuid WHERE visit_id = $1::uuid", v, cs
    )
    await _thu(pool, ca, v, method=method)
    return v


async def _chot(pool: asyncpg.Pool, ca: Ca, cs: str) -> dict[str, object]:  # noqa: F811
    return await ChotSoCaService(pool).chot(
        identity=_ql(ca),
        ngay=now_vn().date().isoformat(),
        ca=await _ca_bay_gio(pool),
        co_so=cs,
    )


async def test_ca_da_chot_khong_hoan_tac_duoc(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca = await _dung(pool)
    cs = await _co_so_rieng(pool)
    v = await _o_co_so(pool, ca, cs)
    cid = await _lan_thu(pool, v, "PAID")
    assert cid is not None
    async with pool.acquire() as conn:
        assert await lan_thu_qua_ca(conn, ca.thu_ngan.clinic_id, [cid]) == set()
    await _chot(pool, ca, cs)
    async with pool.acquire() as conn:
        assert await lan_thu_qua_ca(conn, ca.thu_ngan.clinic_id, [cid]) == {cid}
    # Tab Giao dịch: nút tắt, kèm câu vì sao — máy chủ quyết, màn chỉ hiện.
    hom_nay = now_vn().date().isoformat()
    gd = await CashierBoardService(pool).giao_dich(
        identity=replace(_ql(ca), location_id=cs), tu=hom_nay, den=hom_nay
    )
    dong = next(g for g in gd["giao_dich"] if g["id"] == cid)
    assert dong["hoan_tac"] == {"duoc": False, "ly_do_khong": CAU_QUA_CA}
    with pytest.raises(ConflictError, match="đã chốt"):
        await PaymentService(pool).hoan_tac(
            payment_cycle_id=cid, ly_do="Thu nhầm", identity=ca.thu_ngan
        )
    assert await _lan_thu(pool, v, "PAID") == cid  # phiếu vẫn đứng


async def test_ca_mo_khoa_thi_hoan_tac_lai_duoc(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca = await _dung(pool)
    cs = await _co_so_rieng(pool)
    v = await _o_co_so(pool, ca, cs)
    cid = await _lan_thu(pool, v, "PAID")
    assert cid is not None
    k = await _chot(pool, ca, cs)
    await ChotSoCaService(pool).mo_khoa(
        identity=_ql(ca), chot_id=str(k["id"]), ly_do="Kế toán cần sửa phiếu"
    )
    kq = await PaymentService(pool).hoan_tac(
        payment_cycle_id=cid, ly_do="Thu nhầm", identity=ca.thu_ngan
    )
    assert kq["status"] == "VOIDED"


async def test_ck_cho_xac_minh_huy_duoc_ca_da_chot(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Tiền chưa về két: huỷ lần chờ không đổi số đã thu của ca nào."""
    ca = await _dung(pool)
    cs = await _co_so_rieng(pool)
    v = await _o_co_so(pool, ca, cs, method="TRANSFER")
    cid = await _lan_thu(pool, v, "PENDING_VERIFICATION")
    assert cid is not None
    await _chot(pool, ca, cs)
    kq = await PaymentService(pool).hoan_tac(
        payment_cycle_id=cid, ly_do="Khách chưa chuyển", identity=ca.thu_ngan
    )
    assert kq["status"] == "CANCELLED"
