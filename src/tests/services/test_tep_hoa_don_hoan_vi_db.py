"""Tệp hoá đơn thiếu tiền khi khách dùng ví, gửi thêm, rồi rút ví (24/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_tep_hoa_don_hoan_vi_db.py

Khách đưa bao nhiêu, trừ phần đã trả lại, thì tệp hoá đơn phải cộng đúng bấy nhiêu khi
ví về 0. Tìm ra bởi ``test_tien_mo_phong_mo_rong_db`` (hạt 120, hai người). Phiếu nào
nhận phần thiếu là chuyện của kế toán — chưa ai chốt, nên bài để ``xfail(strict)``.
"""

# ruff: noqa: F811 — fixture pool được import từ bộ test đang có.

from __future__ import annotations

import asyncpg
import pytest

from clinicai.services.hoan_tien_service import HoanTienService
from tests.services.test_check_in_lai_sau_hoan_tac_db import pool  # noqa: F401
from tests.services.test_tai_chinh_kb_dich_vu_db import (  # noqa: F401
    _bo,
    _ca,
    _lam_truoc_thu_sau,
    _luot,
)
from tests.services.test_tai_chinh_sua_loi_2312_db import _tep
from tests.services.test_thu_mot_phan_db import _huy, _tra
from tests.services.test_tra_bang_vi_db import _luot_moi, _tra_vi, _vi

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000


@pytest.mark.xfail(
    strict=True,
    reason="Tiền gửi ví sau lần dùng ví: rút ví trừ vào phiếu món đã bỏ, phần gửi thêm"
    " không lên tệp nào. Cần kế toán chốt phiếu nào nhận.",
)
async def test_dung_vi_gui_them_roi_rut_het_vi(pool: asyncpg.Pool) -> None:
    """500k món A, bỏ. Ví trả món B 300k. Món C 200k khách đưa 300k (gửi ví 100k).
    Ví còn 300k, rút hết. Khách net 500k = B + C; tệp phải 500k."""
    ca, ma = await _ca(pool, a=500, b=300, c=200)
    v1, o, so = await _luot(pool, ca, {"a": ma["a"]}, "dong_tien")
    await _tra(pool, ca, v1)
    await _bo(pool, ca, o["a"])
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["b"])
    await _tra_vi(pool, ca, v2)
    v3, _ = await _luot_moi(pool, ca, so.pid, ma["c"])
    await _tra(pool, ca, v3, 300)
    assert await _vi(pool, so.pid) == 300 * K
    kq = await HoanTienService(pool).hoan_tien_thua(
        identity=ca.thu_ngan, visit_id=v1, method="CASH", so_tien=300 * K
    )
    assert kq["amount"] == 300 * K
    assert await _vi(pool, so.pid) == 0
    tep = await _tep(pool, ca, [v1, v2, v3])
    print("TEP", tep)
    assert sum(tep.values()) == 500 * K, tep


@pytest.mark.xfail(strict=True, reason="Cùng gốc: huỷ phiếu món đã bỏ thay vì rút ví.")
async def test_dung_vi_gui_them_roi_huy_phieu_goc(pool: asyncpg.Pool) -> None:
    """Như trên, món C đưa 600k (gửi ví 400k) rồi huỷ phiếu A (trả 500k). Khách net
    600k, ví còn 100k; B + C = 500k phải lên tệp."""
    ca, ma = await _ca(pool, a=500, b=300, c=200)
    v1, o, so = await _luot(pool, ca, {"a": ma["a"]}, "dong_tien")
    goc = await _tra(pool, ca, v1)
    await _bo(pool, ca, o["a"])
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["b"])
    await _tra_vi(pool, ca, v2)
    v3, _ = await _luot_moi(pool, ca, so.pid, ma["c"])
    await _tra(pool, ca, v3, 600)
    await _huy(pool, ca, v1, goc)
    assert await _vi(pool, so.pid) == 100 * K
    tep = await _tep(pool, ca, [v1, v2, v3])
    print("TEP_HUY", tep)
    assert sum(tep.values()) == 500 * K, tep
