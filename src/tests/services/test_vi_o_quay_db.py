"""Số ví hiện ở quầy đúng NGAY sau lệnh thu, không chờ sổ nghĩa vụ.

    scripts/test-nhanh.sh src/tests/services/test_vi_o_quay_db.py

Sổ nghĩa vụ ghi sau khi lần thu commit (worker su-kien, chậm khoảng một giây). Quầy
tải lại ngay lúc thu xong: đọc sổ thì chip "Ví (còn …)" vẫn hiện tiền vừa tiêu và
không có tin nào tới sửa lại (bấm thật trên staging 23/12). Các test dưới cố ý KHÔNG
chạy worker sau lệnh thu.
"""

from __future__ import annotations

import asyncpg
import pytest

from clinicai.events.catalogue import SO_NGHIA_VU
from clinicai.services.cashier_board_service import CashierBoardService
from clinicai.services.payment_service import PaymentService
from clinicai.services.tai_chinh.vi import vi_cac_khach, vi_kha_dung
from tests.chay_nguoi_dua_tin import chay_ben_nhan
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_tai_chinh_kb_dich_vu_db import _chi_dinh
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca
from tests.services.test_tra_bang_vi_db import K, _luot_moi, _tra_vi, _vi_1080

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _vi_o_quay(pool: asyncpg.Pool, ca: Ca, visit: str) -> int:  # noqa: F811
    b = await CashierBoardService(pool).board(identity=ca.thu_ngan, modes=["dich_vu"])
    (dong,) = [i for i in b["items"] if i["visit_id"] == visit]
    return int(dong["vi"])


async def test_vi_o_quay_giam_ngay_sau_khi_tra_bang_vi(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, ma, _v1, so = await _vi_1080(pool, sb=600, sc=300)
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["sb"])
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    assert await _vi_o_quay(pool, ca, v2) == 1080 * K
    cid = await _tra_vi(pool, ca, v2)
    # Bác sĩ chỉ định thêm: khách còn khoản phải thu nên vẫn ở quầy.
    await _chi_dinh(pool, ca, v2, [ma["sc"]])
    assert await _vi_o_quay(pool, ca, v2) == 480 * K
    # Huỷ phiếu trả bằng ví: tiền về ví và quầy thấy ngay.
    await PaymentService(pool).void_payment(
        payment_cycle_id=cid,
        visit_id=v2,
        kind="dich_vu",
        reason="Thu nhầm, huỷ phiếu",
        identity=ca.thu_ngan,
    )
    assert await _vi_o_quay(pool, ca, v2) == 1080 * K


async def test_vi_tieu_het_thi_quay_hien_khong(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, ma, _v1, so = await _vi_1080(pool, sb=1080, sc=300)
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["sb"])
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    await _tra_vi(pool, ca, v2)
    await _chi_dinh(pool, ca, v2, [ma["sc"]])
    assert await _vi_o_quay(pool, ca, v2) == 0


async def test_vi_theo_lo_dung_tung_khach(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Tính nhiều khách một lượt: tiền không lẫn sang nhau, khớp hàm một khách dùng
    lúc thu; khách không có ví và mã trống không làm hỏng lô."""
    ca, ma, _v1, a = await _vi_1080(pool, sb=600)
    _ca2, _ma2, _v, b = await _vi_1080(pool)
    v2, _ = await _luot_moi(pool, ca, a.pid, ma["sb"])
    await _tra_vi(pool, ca, v2)
    la = "00000000-0000-0000-0000-00000000dead"
    async with pool.acquire() as conn:
        lo = await vi_cac_khach(conn, CLINIC, [a.pid, b.pid, la, None, a.pid])
        assert lo == {a.pid: 480 * K, b.pid: 1080 * K, la: 0}
        assert await vi_kha_dung(conn, CLINIC, a.pid) == 480 * K
        assert await vi_cac_khach(conn, CLINIC, [None]) == {}
