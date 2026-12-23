"""Nút "Hoàn cho khách" / "Hoàn tiền thừa" ghi bao nhiêu thì máy hoàn đúng bấy nhiêu.

    scripts/test-nhanh.sh src/tests/services/test_hoan_dung_so_man_hien_db.py

Ca bấm thật trên staging 24/12/2026: khách gửi dư vào ví, tiêu ví cho dịch vụ khác của
CÙNG lượt, rồi không làm dịch vụ ấy. Tiền thừa của lượt đếm cả tiền gửi (đã tiêu) lẫn
dịch vụ bỏ, nên nút mời hoàn quá số ví còn và máy chủ từ chối: thu ngân không hoàn được
đồng nào. Khối vàng thì ghi số của dịch vụ bỏ mà lệnh lại hoàn cả tiền gửi ví.
"""

from __future__ import annotations

from typing import Any

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.services.cashier_board_service import CashierBoardService
from clinicai.services.hoan_tac_service import HoanTacService
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.payment_service import PaymentService
from clinicai.services.tai_chinh.doc.hoan_duoc import cat_theo_vi
from clinicai.services.tai_chinh.vi import vi_kha_dung
from clinicai.services.tien_thua_service import tien_thua_khi_ve
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_tai_chinh_kb_dich_vu_db import _ca, _chi_dinh, _luot
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca, _khoa

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000


async def _tra(
    pool: asyncpg.Pool,  # noqa: F811
    ca: Ca,
    visit: str,
    method: str,
    thuc_thu: int | None = None,
) -> None:
    await PaymentService(pool).record_payment(
        visit_id=visit,
        kind="dich_vu",
        amount=None,
        clinic_patient_id=None,
        identity=ca.thu_ngan,
        method=method,
        idempotency_key=_khoa(),
        thuc_thu=thuc_thu,
    )


async def _vi(pool: asyncpg.Pool, pid: str) -> int:  # noqa: F811
    async with pool.acquire() as conn:
        return await vi_kha_dung(conn, CLINIC, pid)


async def _khoi_vang(pool: asyncpg.Pool, ca: Ca, visit: str) -> dict[str, Any] | None:  # noqa: F811
    """Khối "Tiền thừa" của lượt ở quầy thu dịch vụ."""
    b = await CashierBoardService(pool).board(identity=ca.thu_ngan, modes=["dich_vu"])
    (luot,) = [i for i in b["items"] if i["visit_id"] == visit]
    kq: dict[str, Any] | None = luot["tien_thua"]
    return kq


async def _bo_sb(
    pool: asyncpg.Pool,  # noqa: F811
    *,
    tra_vi: bool,
) -> tuple[Ca, str, str, dict[str, Any]]:
    """Siêu âm 200k, khách đưa 500k → ví 300k. Thêm dịch vụ 250k cùng lượt, trả bằng
    ví (ví còn 50k) hoặc tiền mặt (ví còn 300k), rồi không làm.
    Trả (ca, lượt, khách, câu trả lời của lệnh bỏ)."""
    ca, ma = await _ca(pool, sa=200, sb=250)
    v, _, so = await _luot(pool, ca, {"sa": ma["sa"]}, "nghia_vu")
    await _tra(pool, ca, v, "CASH", 500 * K)
    o = (await _chi_dinh(pool, ca, v, [ma["sb"]]))[ma["sb"]]
    await _tra(pool, ca, v, "VI" if tra_vi else "CASH")
    assert await _vi(pool, so.pid) == (50 if tra_vi else 300) * K
    kq = await HoanTacService(pool).huy_chi_dinh(
        order_id=o, identity=ca.bac_si, xac_nhan=True, ly_do="Khách không làm"
    )
    return ca, v, so.pid, kq


async def _hoan(
    pool: asyncpg.Pool,  # noqa: F811
    ca: Ca,
    visit: str,
    so_tien: int,
    da_thay: int,
) -> int:
    kq = await HoanTienService(pool).hoan_tien_thua(
        identity=ca.thu_ngan, visit_id=visit, so_tien=so_tien, da_thay=da_thay
    )
    return int(kq["amount"])


async def test_da_tieu_vi_thi_nut_chi_moi_so_vi_con(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Ví 300k (50k chưa tiêu + 250k vừa trả lại); tiền thừa của lượt đếm được 550k.
    Nút mời đúng 300k và bấm thì hoàn được."""
    ca, v, pid, kq = await _bo_sb(pool, tra_vi=True)
    assert await _vi(pool, pid) == 300 * K
    assert sum(kq["hoan_duoc"].values()) == 300 * K
    assert kq["dang_thua"] == 550 * K
    async with pool.acquire() as conn:
        ve = await tien_thua_khi_ve(conn, CLINIC, v)
    assert ve["tong"] == 300 * K
    assert sum(ve["theo_hinh_thuc"].values()) == 300 * K
    assert sum(d["so_tien"] for d in ve["dong"]) == 300 * K
    assert await _hoan(pool, ca, v, 300 * K, kq["dang_thua"]) == 300 * K
    assert await _vi(pool, pid) == 0
    # Ví hết: không nơi nào còn mời hoàn, dù dòng tiền gửi cũ chưa đối trừ.
    assert await _khoi_vang(pool, ca, v) is None
    async with pool.acquire() as conn:
        assert (await tien_thua_khi_ve(conn, CLINIC, v))["tong"] == 0


@pytest.mark.parametrize("tra_vi", [True, False])
async def test_khoi_vang_hoan_dung_so_ghi_tren_nut(
    pool: asyncpg.Pool,  # noqa: F811
    tra_vi: bool,
) -> None:
    """Khối vàng ghi 250k của dịch vụ bỏ: hoàn đúng 250k của dịch vụ ấy, tiền khách
    gửi ví để nguyên, khối vàng hết."""
    ca, v, pid, _ = await _bo_sb(pool, tra_vi=tra_vi)
    truoc = await _vi(pool, pid)
    kh = await _khoi_vang(pool, ca, v)
    assert kh is not None
    assert kh["tong"] == 250 * K
    assert kh["theo_hinh_thuc"] == {"CASH": 250 * K}
    assert await _hoan(pool, ca, v, kh["tong"], kh["dang_thua"]) == 250 * K
    assert await _vi(pool, pid) == truoc - 250 * K
    assert await _khoi_vang(pool, ca, v) is None


async def test_khoi_vang_ghi_dung_dich_vu_se_hoan(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Bỏ hai dịch vụ 250k + 150k mà ví chỉ còn 250k: khối vàng ghi đúng dịch vụ và số
    tiền phiếu hoàn sẽ ghi, không ghi tên dịch vụ khác."""
    ca, ma = await _ca(pool, sa=200, sb=250, sc=150, sd=200)
    v, _, so = await _luot(pool, ca, {"sa": ma["sa"]}, "nghia_vu")
    await _tra(pool, ca, v, "CASH", 650 * K)
    o = await _chi_dinh(pool, ca, v, [ma["sb"], ma["sc"]])
    await _tra(pool, ca, v, "VI")
    # Bỏ theo đúng thứ tự dòng hoá đơn: thứ tự làm lộ hai cách cắt khác nhau.
    for r in await pool.fetch(
        "SELECT source_id FROM payment_bill_line WHERE source_id = ANY($1::text[])"
        " ORDER BY payment_cycle_id, id::text",
        list(o.values()),
    ):
        await HoanTacService(pool).huy_chi_dinh(
            order_id=r["source_id"], identity=ca.bac_si, xac_nhan=True, ly_do="Đổi ý"
        )
    await _chi_dinh(pool, ca, v, [ma["sd"]])
    await _tra(pool, ca, v, "VI")
    assert await _vi(pool, so.pid) == 250 * K
    kh = await _khoi_vang(pool, ca, v)
    assert kh is not None
    assert kh["tong"] == 250 * K
    await _hoan(pool, ca, v, kh["tong"], kh["dang_thua"])
    hoan = await pool.fetch(
        "SELECT bl.source_id AS o, sum(l.amount) AS tien FROM payment_refund_line l"
        " JOIN payment_bill_line bl ON bl.id = l.payment_bill_line_id"
        " WHERE bl.source_id = ANY($1::text[]) GROUP BY 1",
        list(o.values()),
    )
    assert {d["order_id"]: d["so_tien"] for d in kh["dong"]} == {
        r["o"]: int(r["tien"]) for r in hoan
    }


async def test_luot_khong_gan_khach_thi_khong_ap_tran() -> None:
    dong = [{"so_tien": 100, "con_sl": 1, "loai": "BO_CHI_DINH"}]
    assert cat_theo_vi(dong, None) == dong
    assert cat_theo_vi(dong, 0) == []
    assert cat_theo_vi(dong, -50) == []


async def test_bam_hai_lan_khong_hoan_hai_lan(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, v, pid, _ = await _bo_sb(pool, tra_vi=False)
    kh = await _khoi_vang(pool, ca, v)
    assert kh is not None
    await _hoan(pool, ca, v, kh["tong"], kh["dang_thua"])
    with pytest.raises(ConflictError, match="vừa thay đổi"):
        await _hoan(pool, ca, v, kh["tong"], kh["dang_thua"])
    assert await _vi(pool, pid) == 300 * K
