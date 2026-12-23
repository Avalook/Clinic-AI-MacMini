"""Các lỗi số tiền tìm ra khi soát tài chính 23/12/2026 — liệu trình, thuốc, khám.

scripts/test-nhanh.sh src/tests/services/test_tai_chinh_sua_loi_2312_goi_thuoc_db.py
"""

# ruff: noqa: F811 — fixture được import từ bộ test đang có.

from __future__ import annotations

from typing import Any

import asyncpg
import pytest

from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.luot_kham_service import LuotKhamService
from clinicai.services.payment_service import PaymentService
from clinicai.services.phi_kham_service import PhiKhamService
from clinicai.services.tai_chinh.gia_tri import gia_tri_cac_luot
from clinicai.services.tai_chinh.nghia_vu import so_du_cac_goi
from clinicai.services.tai_chinh.vi import vi_kha_dung
from tests.chay_nguoi_dua_tin import chay_ben_nhan
from tests.services.test_hoan_thuoc_lap_db import _lan
from tests.services.test_khach_tra_thuoc_db import _da_giao
from tests.services.test_khach_tra_thuoc_db import _tra as _tra_thuoc
from tests.services.test_kho_quay_db import co  # noqa: F401
from tests.services.test_lieu_trinh_db import (
    GIA,
    LT,
    _khoa,
    buoi_song,
    chi_dinh,
    dung_ca,
    lam_xong,
    luot,
    tao,
)
from tests.services.test_lieu_trinh_tien_db import hoa_don, lt_da_tra_truoc
from tests.services.test_lieu_trinh_tien_dung_db import dung_lt, huy
from tests.services.test_luot_kham_service_db import CLINIC
from tests.services.test_thu_dich_vu_nhieu_lan_db import _hd, _phi_kham_con, _thu
from tests.services.test_tien_thuoc_cp1_db import q  # noqa: F401
from tests.services.test_tien_thuoc_cp5_db import _hoan
from tests.tai_chinh_kb import BEN_NHAN

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

GIAM_20 = {"discount_type": "PERCENT", "discount_value": 20, "discount_reason": "Quen"}


async def _pid(pool: asyncpg.Pool, visit: str) -> str:
    return str(
        await pool.fetchval(
            "SELECT clinic_patient_id FROM visit WHERE visit_id = $1::uuid", visit
        )
    )


async def _vi(pool: asyncpg.Pool, pid: str) -> int:
    async with pool.acquire() as c:
        return await vi_kha_dung(c, CLINIC, pid)


async def _thu_lt(ca: LT, visit: str, **them: Any) -> None:
    await PaymentService(ca.pool).record_payment(
        visit_id=visit,
        kind="dich_vu",
        amount=None,
        clinic_patient_id=None,
        identity=ca.thu_ngan,
        bill_revision=(await hoa_don(ca, visit)).revision,
        method="CASH",
        idempotency_key=_khoa(),
        quay="dich_vu",
        **them,
    )


# ── Ví của liệu trình theo số tiền khách THẬT đã trả ────────────────────────


@pytest.mark.parametrize(
    ("them", "tra_not", "nop"),
    [
        (GIAM_20, False, 800),
        ({"thuc_thu": 400}, False, 400),
        ({"thuc_thu": 400}, True, 1000),
    ],
)
async def test_buoi_le_huy_roi_dung_goi_vi_bang_tien_da_nop(
    pool: asyncpg.Pool, them: dict[str, Any], tra_not: bool, nop: int
) -> None:
    """Buổi 1.000đ được giảm / trả thiếu, huỷ buổi rồi dừng liệu trình: ví đúng bằng
    số khách đã nộp, không phải đơn giá."""
    assert GIA == 1000
    ca = await dung_ca(pool)
    v = await luot(ca, dieu_tri=True)
    o = await chi_dinh(ca, v)
    lt = await tao(ca, v, 5, order=o)
    await _thu_lt(ca, v, **them)
    if tra_not:
        await _thu_lt(ca, v)
    await huy(ca, o)
    await dung_lt(ca, lt["id"])
    assert await _vi(pool, await _pid(pool, v)) == nop


async def test_buoi_giam_gia_huy_roi_dung_cho_buoi_sau(pool: asyncpg.Pool) -> None:
    """Buổi giảm còn 800đ, huỷ, tiền giữ trong gói rồi dùng cho buổi sau: buổi sau là
    800đ doanh thu, khách không nợ, không còn ví — không phải 1.000đ."""
    ca = await dung_ca(pool)
    v = await luot(ca, dieu_tri=True)
    o = await chi_dinh(ca, v)
    lt = await tao(ca, v, 5, order=o)
    await _thu_lt(ca, v, **GIAM_20)
    await huy(ca, o)
    pid = await _pid(pool, v)

    async def goi() -> tuple[int, int, int]:
        async with pool.acquire() as c:
            (_, sd) = (await so_du_cac_goi(c, CLINIC, [pid]))[f"lieu_trinh:{lt['id']}"]
        return (sd.nhan_truoc, sd.vi, sd.khach_no)

    assert await goi() == (800, 0, 0)
    v2 = await luot(ca, dieu_tri=True)
    o2 = await chi_dinh(ca, v2)
    b = await buoi_song(ca, o2)
    assert b is not None and b["tra_truoc"]
    await lam_xong(ca, o2)
    assert await goi() == (0, 0, 0)
    async with pool.acquire() as c:
        nguon = await gia_tri_cac_luot(c, CLINIC, [v2])
    assert [gia for d, gia in nguon.values() if d.nguon_id == o2] == [800]


async def test_goi_tra_truoc_ba_buoi_lam_hai(pool: asyncpg.Pool) -> None:
    """Trả trước 3 buổi, làm 2, dừng: ví còn đúng một buổi."""
    ca = await dung_ca(pool)
    lt, _ = await lt_da_tra_truoc(ca, 5, 3)
    for _i in range(2):
        v = await luot(ca, dieu_tri=True)
        await lam_xong(ca, await chi_dinh(ca, v))
    await dung_lt(ca, lt["id"])
    assert await _vi(pool, await _pid(pool, v)) == GIA


# ── Thuốc: kho nhận lại và quầy trả tiền xen kẽ ─────────────────────────────


async def test_tra_thuoc_hai_dot_xen_hoan_tien(
    co: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """10 viên × 5.000đ. Trả 4 viên, quầy hoàn 20.000đ, trả nốt 6 viên: phiếu kho sau
    ghi 30.000đ, ví còn 30.000đ, doanh thu thuốc về 0."""
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "0")
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0")
    g = await _da_giao(co, 10)
    lan = await _lan(co, g)
    await _tra_thuoc(co, g, 4)
    await _hoan(co.q, lan, 4)
    await _tra_thuoc(co, g, 6)
    await chay_ben_nhan(co.q.pool, *BEN_NHAN)
    phieu = [
        int(r["so_tien"])
        for r in await co.q.pool.fetch(
            "SELECT t.so_tien FROM tien_hoan_thuoc t"
            " JOIN drug_return r ON r.id = t.drug_return_id"
            " WHERE r.original_dispense_txn_id = $1::uuid ORDER BY t.so_tien",
            g["txn"],
        )
    ]
    assert phieu == [20_000, 30_000]
    assert await _vi(co.q.pool, g["khach"]) == 30_000
    dt = await co.q.pool.fetchval(
        "SELECT sum(so_tien) FROM so_doanh_thu WHERE nguon_id = $1", g["rx"]
    )
    assert int(dt) == 0


# ── Dịch vụ khám đã hoàn tiền rồi chọn lại ──────────────────────────────────


async def test_dich_vu_kham_hoan_het_roi_chon_lai(q: Any) -> None:
    """Thu dịch vụ khám A, bỏ, hoàn hết tiền, rồi chọn lại A: khám xong thì quầy đòi
    bao nhiêu, doanh thu và nợ trong sổ đúng bấy nhiêu."""
    a = await _phi_kham_con(q, f"Khám A {q.duoi}", 180_000)
    b = await _phi_kham_con(q, f"Khám B {q.duoi}", 220_000)
    svc = PhiKhamService(q.pool)

    async def chon(*ids: str) -> None:
        await svc.chon(visit_id=q.visit_id, ids=list(ids), identity=q.bac_si)

    await chon(a)
    await _thu(q, bill_revision=(await _hd(q)).revision)
    await chon(a, b)
    await chon(b)
    await HoanTienService(q.pool).hoan_tien_thua(
        identity=q.thu_ngan, visit_id=q.visit_id
    )
    await chon(a, b)
    await chon(a)
    await q.pool.execute(
        "UPDATE consultation SET status = 'in_progress', started_at = now()"
        " WHERE id = $1::uuid",
        q.consultation_id,
    )
    await LuotKhamService(q.pool).complete_consultation(
        consultation_id=q.consultation_id,
        outcome="NO_SERVICES",
        requirements=None,
        identity=q.bac_si,
        idempotency_key=_khoa(),
    )
    await chay_ben_nhan(q.pool, *BEN_NHAN)
    dt = await q.pool.fetchval(
        "SELECT sum(so_tien) FROM so_doanh_thu WHERE visit_id = $1::uuid", q.visit_id
    )
    no = await q.pool.fetchval(
        "SELECT so_du_khach_no FROM so_nghia_vu WHERE visit_id = $1::uuid"
        " ORDER BY seq DESC LIMIT 1",
        q.visit_id,
    )
    assert int((await _hd(q)).tong) == 180_000
    assert (int(dt), int(no)) == (180_000, 180_000)
