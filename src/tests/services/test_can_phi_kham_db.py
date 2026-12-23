"""M6 "tick thay": phí khám mặc định đã thu, BS tick dịch vụ khám → khách chỉ trả chênh.

scripts/test-nhanh.sh src/tests/services/test_can_phi_kham_db.py
"""

# ruff: noqa: F811 — fixture pool / kb được import từ bộ test đang có.

from __future__ import annotations

import uuid

import pytest

from clinicai.services.bill_service import HoaDon, hoa_don_con_no
from clinicai.services.payment_service import PaymentService
from clinicai.services.phi_kham_service import PhiKhamService
from clinicai.services.tai_chinh.gia_tri import gia_tri_cac_luot
from tests.services.test_luot_kham_service_db import CLINIC, KichBan
from tests.services.test_phi_kham_chon_db import _dich_vu_kham

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _hoa_don(kb: KichBan) -> tuple[HoaDon, list[int]]:
    async with kb.pool.acquire() as conn:
        hd = await hoa_don_con_no(conn, clinic_id=CLINIC, visit_id=kb.visit_id)
    return hd, [int(d.thanh_tien or 0) for d in hd.dong if d.source_type == "exam"]


async def _thu(kb: KichBan) -> None:
    hd, _ = await _hoa_don(kb)
    await PaymentService(kb.pool).record_payment(
        visit_id=kb.visit_id,
        kind="dich_vu",
        amount=None,
        clinic_patient_id=None,
        identity=kb.le_tan,
        bill_revision=hd.revision,
        method="CASH",
        idempotency_key=uuid.uuid4().hex,
    )


async def _luot_kham_xong(kb: KichBan, gia_mac_dinh: int) -> None:
    """Lượt khám thường (tự cộng phí khám), bác sĩ đã khám xong."""
    st = await kb.pool.fetchval(
        "SELECT id::text FROM service_type WHERE clinic_id = $1::uuid"
        " AND NOT coalesce(di_thang_phong, false)"
        " AND nhom IS DISTINCT FROM 'DIEU_TRI' AND code <> 'THU_THUAT'"
        " ORDER BY code LIMIT 1",
        CLINIC,
    )
    await kb.pool.execute(
        "UPDATE service_type SET gia_mac_dinh = $2 WHERE id = $1::uuid",
        st,
        gia_mac_dinh,
    )
    await kb.pool.execute(
        "UPDATE visit SET service_type_id = $2::uuid, exam_completed_at = now()"
        " WHERE visit_id = $1::uuid",
        kb.visit_id,
        st,
    )
    await kb.pool.execute(
        "INSERT INTO consultation (clinic_id, visit_id, round_no, kind, status,"
        " doctor_staff_id, started_by, started_at, completed_by, completed_at,"
        " outcome) VALUES ($1::uuid, $2::uuid, 1, 'PRIMARY', 'completed', $3::uuid,"
        " $3::uuid, now(), $3::uuid, now(), 'NO_SERVICES')",
        CLINIC,
        kb.visit_id,
        kb.bac_si.staff_id,
    )


async def test_khach_chi_tra_chenh_va_khong_thu_hai_lan(kb: KichBan) -> None:
    await _luot_kham_xong(kb, 300_000)
    a = await _dich_vu_kham(kb, "Khám A cấn phí (thử)", 500_000)
    b = await _dich_vu_kham(kb, "Khám B cấn phí (thử)", 200_000)
    svc = PhiKhamService(kb.pool)
    assert (await _hoa_don(kb))[1] == [300_000]
    await _thu(kb)

    await svc.chon(visit_id=kb.visit_id, ids=[a], identity=kb.bac_si)
    hd, tien = await _hoa_don(kb)
    assert tien == [200_000]
    assert any("300.000đ" in c for c in hd.canh_bao)
    await _thu(kb)
    assert (await _hoa_don(kb))[1] == []

    # Số mặc định đã dùng hết cho A → B thu đủ.
    await svc.chon(visit_id=kb.visit_id, ids=[a, b], identity=kb.bac_si)
    assert (await _hoa_don(kb))[1] == [200_000]


async def test_tick_re_hon_thi_khong_doi_them_va_gia_tri_bang_dich_vu(
    kb: KichBan,
) -> None:
    await _luot_kham_xong(kb, 300_000)
    c = await _dich_vu_kham(kb, "Khám C rẻ hơn (thử)", 100_000)
    await _thu(kb)
    await PhiKhamService(kb.pool).chon(
        visit_id=kb.visit_id, ids=[c], identity=kb.bac_si
    )
    assert (await _hoa_don(kb))[1] == []
    async with kb.pool.acquire() as conn:
        nguon = await gia_tri_cac_luot(conn, CLINIC, [kb.visit_id])
    d, gia = nguon[("exam", f"exam-{kb.visit_id}")]
    # Thu 300k, khám chỉ đáng 100k → 200k còn lại là tiền thừa (ví).
    assert (d.giu, gia) == (300_000, 100_000)
