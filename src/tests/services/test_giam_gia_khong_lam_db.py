"""Đã giảm giá, đã thu, rồi khách không làm: trả lại đúng tiền khách THẬT đã trả.

    scripts/test-nhanh.sh src/tests/services/test_giam_gia_khong_lam_db.py

Ma trận Tuyền hỏi 22/12/2026. Phiếu mẫu 450k = a 250k + b 200k. Số mong đợi tính
tay: phần giảm chia theo giá từng món, nên giảm 45k thì a còn 225k, b còn 180k.
"""

from __future__ import annotations

from typing import Any

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.tai_chinh.vi import vi_kha_dung
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_tai_chinh_kb_dich_vu_db import _bo, _ca, _luot, _xac_minh
from tests.services.test_thu_mot_phan_db import _con_no, _tra
from tests.services.test_tra_bang_vi_db import _luot_moi
from tests.services.test_xu_ly_no_db import _quan_ly

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000


def _giam(loai: str, so: int) -> dict[str, Any]:
    return {
        "discount_type": loai,
        "discount_value": so,
        "discount_reason": "Khách quen",
    }


G45 = _giam("AMOUNT", 45 * K)


async def _vi(pool: asyncpg.Pool, visit: str) -> int:  # noqa: F811
    async with pool.acquire() as conn:
        khach = await conn.fetchval(
            "SELECT clinic_patient_id::text FROM visit WHERE visit_id = $1::uuid",
            visit,
        )
        return await vi_kha_dung(conn, CLINIC, khach)


@pytest.mark.parametrize(
    ("giam", "bo", "nghin", "no", "tra_lai"),
    [
        pytest.param(_giam("PERCENT", 20), "b", None, 0, 160_000, id="20%-mot-mon"),
        pytest.param(_giam("PERCENT", 20), "ab", None, 0, 360_000, id="20%-ca-phieu"),
        pytest.param(G45, "b", None, 0, 180_000, id="45k-mot-mon"),
        pytest.param(G45, "ab", None, 0, 405_000, id="45k-ca-phieu"),
        pytest.param(_giam("PERCENT", 100), "b", None, 0, 0, id="mien-phi"),
        # Chia không tròn đồng: cả phiếu vẫn trả đúng số đã thu, không lệch 1đ.
        pytest.param(_giam("AMOUNT", 33_333), "ab", None, 0, 416_667, id="so-le"),
        pytest.param(G45, "ab", 200, 0, 200_000, id="tra-thieu-ca-phieu"),
        # Trả dư 95k + món bỏ 180k.
        pytest.param(G45, "b", 500, 0, 275_000, id="tra-du"),
    ],
)
async def test_tra_lai_dung_tien_that(
    pool: asyncpg.Pool,  # noqa: F811
    giam: dict[str, Any],
    bo: str,
    nghin: int | None,
    no: int,
    tra_lai: int,
) -> None:
    ca, ma = await _ca(pool, a=250, b=200)
    v, o, _ = await _luot(pool, ca, ma, "nghia_vu")
    await _tra(pool, ca, v, nghin, **giam)
    for mon in bo:
        await _bo(pool, ca, o[mon])
    assert (await _vi(pool, v), await _con_no(pool, v)) == (tra_lai, no)
    svc, ql = HoanTienService(pool), await _quan_ly(pool, ca)
    assert (await svc.hoan_tien_thua(identity=ql, visit_id=v))["amount"] == tra_lai
    assert await _vi(pool, v) == 0
    lai = await svc.hoan_tien_thua(identity=ql, visit_id=v)
    assert (lai["already"], lai["amount"]) == (True, 0)


async def test_tra_thieu_bo_mot_mon_khong_mat_tien(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Trả 200k trên 405k rồi bỏ b: khách còn thiếu 225 − 200 = 25k.

    CHỖ HỞ (22/12/2026, chờ Tuyền chốt): hai món chỉ định cùng lúc thì phần trả
    thiếu rơi vào món nào là theo mã ngẫu nhiên (``chia_con_no``). Rơi vào b thì ví 0,
    nợ 25k; rơi vào a thì ví 180k mà vẫn nợ 205k. Cả hai cùng hiệu số, nên chỉ kiểm
    hiệu số; chốt luật "bù nợ trước" xong thì kiểm từng số.
    """
    ca, ma = await _ca(pool, a=250, b=200)
    v, o, _ = await _luot(pool, ca, ma, "nghia_vu")
    await _tra(pool, ca, v, 200, **G45)
    await _bo(pool, ca, o["b"])
    assert await _vi(pool, v) - await _con_no(pool, v) == -25 * K


@pytest.mark.parametrize("bo_truoc", [True, False])
async def test_tien_mat_va_chuyen_khoan(pool: asyncpg.Pool, bo_truoc: bool) -> None:  # noqa: F811
    """Bỏ món trước hay sau khi xác minh chuyển khoản đều ra 180k."""
    ca, ma = await _ca(pool, a=250, b=200)
    v, o, _ = await _luot(pool, ca, ma, "nghia_vu")
    phan = [
        {"hinh_thuc": "CASH", "so_tien": 105 * K},
        {"hinh_thuc": "TRANSFER", "so_tien": 300 * K},
    ]
    cid = await _tra(pool, ca, v, phan=phan, **G45)
    if bo_truoc:
        await _bo(pool, ca, o["b"])
        assert await _vi(pool, v) == 0  # tiền chưa chắc đã về
    await _xac_minh(pool, ca, v, cid)
    if not bo_truoc:
        await _bo(pool, ca, o["b"])
    assert await _vi(pool, v) == 180 * K


async def test_hoan_nhieu_lan_khong_vuot(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, ma = await _ca(pool, a=250, b=200)
    v, o, _ = await _luot(pool, ca, ma, "nghia_vu")
    await _tra(pool, ca, v, **G45)
    await _bo(pool, ca, o["b"])
    svc, ql = HoanTienService(pool), await _quan_ly(pool, ca)
    await svc.hoan_tien_thua(identity=ql, visit_id=v, so_tien=100 * K)
    with pytest.raises(ConflictError, match="chỉ còn 80.000đ"):
        await svc.hoan_tien_thua(identity=ql, visit_id=v, so_tien=90 * K)
    await svc.hoan_tien_thua(identity=ql, visit_id=v, so_tien=79_999)
    await svc.hoan_tien_thua(identity=ql, visit_id=v, so_tien=1)
    tong = await pool.fetchval(
        "SELECT sum(amount) FROM payment_refund WHERE visit_id = $1::uuid", v
    )
    assert (int(tong), await _vi(pool, v)) == (180 * K, 0)


async def test_tra_bang_vi_co_giam(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Ví 500k, trả bằng ví món 200k giảm 20k → ví 320k; bỏ món → ví về 500k. Hoàn
    180k rồi thì cả ví chỉ còn 320k: tổng tiền ra không quá 500k khách đã đưa."""
    ca, ma = await _ca(pool, x=500, y=200)
    v1, o1, so = await _luot(pool, ca, {"x": ma["x"]}, "nghia_vu")
    await _tra(pool, ca, v1)
    await _bo(pool, ca, o1["x"])
    v2, y = await _luot_moi(pool, ca, so.pid, ma["y"])
    await _tra(pool, ca, v2, method="VI", **_giam("AMOUNT", 20 * K))
    assert await _vi(pool, v2) == 320 * K
    await _bo(pool, ca, y)
    assert await _vi(pool, v2) == 500 * K
    svc, ql = HoanTienService(pool), await _quan_ly(pool, ca)
    assert (await svc.hoan_tien_thua(identity=ql, visit_id=v2))["amount"] == 180 * K
    with pytest.raises(ConflictError, match="ví của khách sẽ âm"):
        await svc.hoan_tien_thua(identity=ql, visit_id=v1)
    kq = await svc.hoan_tien_thua(identity=ql, visit_id=v1, so_tien=320 * K)
    assert (kq["amount"], await _vi(pool, v2)) == (320 * K, 0)
