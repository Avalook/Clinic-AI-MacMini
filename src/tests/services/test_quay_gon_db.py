"""Quầy dịch vụ chỉ nhận lượt màn có hiện (25/12/2026) — đo trên bảng quầy THẬT.

    scripts/test-nhanh.sh src/tests/services/test_quay_gon_db.py

`quay_gon.bo_luot_khong_hien` bỏ lượt đã về mà màn không vẽ. Bỏ nhầm là khách còn nợ
biến khỏi quầy, nên canh bằng hoá đơn thật chứ không bằng dict giả.
"""

from __future__ import annotations

import asyncpg
import pytest

from clinicai.services.cashier_board_service import CashierBoardService
from clinicai.services.cong_no_service import CongNoService
from clinicai.services.hoan_tac_service import HoanTacService
from tests.services.test_check_in_lai_sau_hoan_tac_db import pool  # noqa: F401
from tests.services.test_mo_phong_dong_tien_db import (  # noqa: F401
    _lam_truoc_thu_sau,
    _lam_xong,
    _luot,
    _thu,
    _ve,
)
from tests.services.test_thu_tien_xep_phong_mang_sang_db import _dung

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def test_khach_da_ve_con_viec_o_quay_thi_van_hien(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    ca = await _dung(pool)

    no, o = await _luot(pool, ca)
    await _lam_xong(pool, ca, o)
    await CongNoService(pool).ghi(identity=ca.le_tan, visit_id=no, ly_do="Quên ví")
    await _ve(pool, ca, no)

    xong, o = await _luot(pool, ca)
    await _thu(pool, ca, xong)
    await _lam_xong(pool, ca, o)

    thua, o = await _luot(pool, ca)
    await _thu(pool, ca, thua)

    con_o_day, _ = await _luot(pool, ca)

    bang = CashierBoardService(pool)
    truoc = await bang.board(identity=ca.thu_ngan, modes=["dich_vu"])
    # Khách còn ở phòng khám thì chưa ai bị bỏ, kể cả người đã thu xong.
    assert {no, xong, thua, con_o_day} <= {i["visit_id"] for i in truoc["items"]}

    await _ve(pool, ca, xong)
    await HoanTacService(pool).huy_chi_dinh(
        order_id=o, identity=ca.bac_si, xac_nhan=True, ly_do="Khách đổi ý"
    )
    await pool.execute(
        "UPDATE visit SET closed_at = now() WHERE visit_id = $1::uuid", thua
    )

    sau = await bang.board(identity=ca.thu_ngan, modes=["dich_vu"])
    hien = {i["visit_id"] for i in sau["items"]}
    assert {no, thua, con_o_day} <= hien
    assert xong not in hien
    assert sau["dem"]["luot_an"] == truoc["dem"]["luot_an"] + 1
    assert xong not in {p["visit_id"] for p in sau["paid"]}
