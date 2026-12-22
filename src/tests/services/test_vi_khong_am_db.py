"""Ví không âm trên các đường HOÀN TÁC (không chỉ lúc trả bằng ví / hoàn tiền).

    scripts/test-nhanh.sh src/tests/services/test_vi_khong_am_db.py

Đường huỷ phiếu thu dựng tiền thật. Ba đường còn lại (liệu trình, tick phí khám,
hoàn tác trả thuốc) kiểm DÂY NỐI: giả ví đang âm thì lệnh phải 409 và không ghi gì.
"""

# ruff: noqa: F811 — fixture pool / kb / q / co được import từ bộ test đang có.

from __future__ import annotations

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.services.payment_service import PaymentService
from clinicai.services.phi_kham_service import PhiKhamService
from clinicai.services.tai_chinh import vi
from tests.services.test_khach_tra_thuoc_db import _hoan_tac, _tra
from tests.services.test_kho_quay_db import Co, _don, _nhap_kho, co  # noqa: F401
from tests.services.test_lieu_trinh_db import _khoa as _khoa_lt
from tests.services.test_lieu_trinh_db import doc, dung_ca
from tests.services.test_lieu_trinh_tien_db import lt_da_tra_truoc
from tests.services.test_lieu_trinh_tien_dung_db import mo_lai
from tests.services.test_luot_kham_service_db import CLINIC, KichBan
from tests.services.test_phi_kham_chon_db import _dich_vu_kham
from tests.services.test_tien_thuoc_cp1_db import q  # noqa: F401
from tests.services.test_tien_thuoc_cp3_db import _thu as _thu_thuoc
from tests.services.test_tra_bang_vi_db import _luot_moi, _tra_vi, _vi, _vi_1080

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest.fixture
def vi_am(monkeypatch: pytest.MonkeyPatch) -> None:
    """Từ đây ví của mọi khách tính ra −1.000đ."""

    async def am(conn: asyncpg.Connection, clinic_id: str, khach: str) -> int:
        return -1000

    monkeypatch.setattr(vi, "vi_kha_dung", am)


async def test_khong_huy_duoc_phieu_goc_khi_tien_du_da_tra_luot_khac(
    pool: asyncpg.Pool,
) -> None:
    """Phiếu gốc 1.080k, dịch vụ bỏ → ví; 600k đã trả lượt 2. Huỷ phiếu gốc thì
    ví còn −600k → 409, phiếu vẫn PAID."""
    ca, ma, v1, so = await _vi_1080(pool, sb=600)
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["sb"])
    await _tra_vi(pool, ca, v2)
    cid = await pool.fetchval(
        "SELECT payment_cycle_id::text FROM payment_cycle WHERE visit_id = $1::uuid",
        v1,
    )
    with pytest.raises(ConflictError, match="ví của khách sẽ âm 600.000đ"):
        await PaymentService(pool).void_payment(
            payment_cycle_id=cid,
            visit_id=v1,
            kind="dich_vu",
            reason="Thu nhầm, huỷ phiếu",
            identity=ca.thu_ngan,
        )
    assert (
        await pool.fetchval(
            "SELECT status FROM payment_cycle WHERE payment_cycle_id = $1::uuid", cid
        )
        == "PAID"
    )
    assert await _vi(pool, so.pid) == 480_000


async def test_lenh_lieu_trinh_lam_vi_am_thi_409(
    pool: asyncpg.Pool, request: pytest.FixtureRequest
) -> None:
    ca = await dung_ca(pool, gia=600_000)
    lt, _ = await lt_da_tra_truoc(ca, 5, 5)
    d = await doc(ca, lt["id"])
    await ca.svc.dung(
        identity=ca.bac_si,
        lieu_trinh_id=lt["id"],
        expected_revision=d["revision"],
        ly_do="Khách chuyển viện",
        idempotency_key=_khoa_lt(),
    )
    request.getfixturevalue("vi_am")
    with pytest.raises(ConflictError, match="ví của khách sẽ âm"):
        await mo_lai(ca, lt["id"])
    assert (await doc(ca, lt["id"]))["trang_thai"] == "DUNG"


async def test_tick_phi_kham_lam_vi_am_thi_409(
    kb: KichBan, request: pytest.FixtureRequest
) -> None:
    a = await _dich_vu_kham(kb, "Khám thử ví âm", 300_000)
    svc = PhiKhamService(kb.pool)
    request.getfixturevalue("vi_am")
    with pytest.raises(ConflictError, match="ví của khách sẽ âm"):
        await svc.chon(visit_id=kb.visit_id, ids=[a], identity=kb.bac_si)
    assert (await svc.doc(visit_id=kb.visit_id, identity=kb.bac_si))["da_chon"] == []


async def test_hoan_tac_tra_thuoc_lam_vi_am_thi_409(
    co: Co, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "0")
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0")
    pool = co.q.pool
    rx, drug = await _don(co, 5)
    await pool.execute(
        "UPDATE drug_catalog SET unit_price = 100000 WHERE id = $1::uuid", drug
    )
    khach = await pool.fetchval(
        "SELECT clinic_patient_id::text FROM visit"
        " WHERE clinic_id = $1::uuid AND visit_id = $2::uuid",
        CLINIC,
        co.q.visit_id,
    )
    lo = await _nhap_kho(co, drug, 20)
    await _thu_thuoc(co.q)
    from clinicai.services.pharmacy_service import PharmacyService

    await PharmacyService(pool).cap_phat(
        identity=co.ds, prescription_id=rx, drug_batch_id=lo, so_luong=5
    )
    txn = await pool.fetchval(
        "SELECT id::text FROM inventory_txn WHERE ref_id = $1::uuid"
        " AND txn_type = 'DISPENSE'",
        rx,
    )
    phieu = await _tra(co, {"txn": str(txn), "khach": khach}, 2)
    request.getfixturevalue("vi_am")
    with pytest.raises(ConflictError, match="ví của khách sẽ âm"):
        await _hoan_tac(co, phieu["id"])
    assert not await pool.fetchval(
        "SELECT EXISTS (SELECT 1 FROM phieu_kho WHERE hoan_tac_cua = $1::uuid)",
        phieu["id"],
    )
