"""Lệnh ghi tiền trong các ca chen nhau dễ sai (soát trước PR 22–23/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_tai_chinh_ghi_dung_db.py

Mỗi bài dựng lại một lỗi thật tìm thấy lúc soát: bù nợ vào phiếu chuyển khoản chưa
về, đặt lại món mà số đã bù vẫn nằm đó, tiền theo dịch vụ sang hôm sau bị mất khỏi
ví, phiếu có trừ tiền khám luôn bị báo "hoá đơn đã đổi".
"""

# ruff: noqa: F811 — fixture pool / kb được import từ bộ test đang có.

from __future__ import annotations

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.permissions import cache
from clinicai.services import chi_dinh_cu_service
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.payment_service import PaymentService
from clinicai.services.phi_kham_service import PhiKhamService
from clinicai.services.tai_chinh.doc.da_ve_con_cho import da_ve_con_cho
from clinicai.services.tai_chinh.ghi.xu_ly_no import hoan_vi
from tests.services.test_bu_no_cung_luot_db import _bo, _dat_lai, _dung, _lan_bu, _so
from tests.services.test_can_phi_kham_db import _hoa_don, _luot_kham_xong, _thu
from tests.services.test_luot_kham_service_db import CLINIC, KichBan, _nguoi
from tests.services.test_mo_phong_dong_tien_db import _thu as _thu_het
from tests.services.test_phi_kham_chon_db import _dich_vu_kham
from tests.services.test_tai_chinh_kb_dich_vu_db import (
    _ca,
    _chi_dinh,
    _luot,
    _xac_minh,
)
from tests.services.test_thu_mot_phan_db import _tra
from tests.services.test_thu_tien_xep_phong_mang_sang_db import (
    _check_in,
    _dong_luot,
    _khoa,
    _lui_ngay,
)
from tests.services.test_tra_bang_vi_db import _luot_moi, _tra_vi, _vi
from tests.so_ck import so_ck

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000


async def test_phieu_thieu_con_cho_chuyen_khoan_thi_chua_bu(
    pool: asyncpg.Pool,
) -> None:
    """a 200k trả tiền mặt đủ; c 100k chuyển khoản 40k còn chờ về, thiếu 60k. Bỏ a:
    chưa bù vào phiếu chờ (nó có thể bị huỷ). Tiền về rồi mới bù 60k."""
    ca, ma = await _ca(pool, a=200, c=100)
    v, o, _ = await _luot(pool, ca, {"a": ma["a"]}, "nghia_vu")
    await _tra(pool, ca, v)
    await _chi_dinh(pool, ca, v, [ma["c"]])
    cid = await _tra(pool, ca, v, 40, method="TRANSFER")
    kq = await _bo(pool, ca, o["a"])
    assert kq["bu_no"] == 0 and await _lan_bu(pool, v) == []
    await _xac_minh(pool, ca, v, cid)
    assert len(await _lan_bu(pool, v)) == 1
    assert await _so(pool, v) == (140 * K, 0)


async def test_dat_lai_mon_thi_nha_so_da_bu_du_vi_con_duong(
    pool: asyncpg.Pool,
) -> None:
    """Bỏ b 200k → bù hết vào a. Khách có 300k ở lượt khác nên ví không âm khi đặt
    lại b; số đã bù vẫn phải nhả, không thì một 200k trả cho cả a lẫn b."""
    ca, ma, v, o, so = await _dung(pool, "ba", a=250, b=200)
    await _tra(pool, ca, v, 200)
    bo = await _bo(pool, ca, o["b"])
    assert len(await _lan_bu(pool, v)) == 1
    v2, a2 = await _luot_moi(pool, ca, so.pid, ma["a"])
    await _tra(pool, ca, v2)
    await _bo(pool, ca, a2)
    assert await _vi(pool, so.pid) == 250 * K
    await _dat_lai(pool, ca, bo)
    assert await _lan_bu(pool, v) == []
    # Ví là của khách (250k ở lượt 2); lượt này nợ lại đủ 250k của a.
    assert await _so(pool, v) == (250 * K, 250 * K)


async def test_tien_theo_dich_vu_mang_sang_luot_sau(pool: asyncpg.Pool) -> None:
    """Trả 500k hôm trước, hôm sau bác sĩ bấm "Làm hôm nay" rồi khách không làm: ví
    phải có đủ 500k dù lượt hôm nay chưa thu đồng nào."""
    ca, ma = await _ca(pool, a=500)
    cu, o, so = await _luot(pool, ca, ma, "nghia_vu")
    await _thu_het(pool, ca, cu)
    await _dong_luot(pool, cu)
    await _lui_ngay(pool, cu)
    moi = await _check_in(pool, ca, so.pid, ca.loai_kham)
    await chi_dinh_cu_service.lam_hom_nay(
        pool, visit_id=moi, order_id=o["a"], identity=ca.bac_si
    )
    assert await _vi(pool, so.pid) == 0
    await _bo(pool, ca, o["a"])
    assert await _vi(pool, so.pid) == 500 * K


async def test_chuyen_khoan_tra_chenh_kham_khong_bao_hoa_don_doi(kb: KichBan) -> None:
    """Đã trả 300k khám, tick dịch vụ khám 500k, chuyển khoản phần chênh 200k: xác
    minh đúng số thì phiếu KHÔNG bị gắn "cần đối soát"."""
    await _luot_kham_xong(kb, 300_000)
    a = await _dich_vu_kham(kb, "Khám chênh chuyển khoản (thử)", 500_000)
    await _thu(kb)
    await PhiKhamService(kb.pool).chon(
        visit_id=kb.visit_id, ids=[a], identity=kb.bac_si
    )
    hd, tien = await _hoa_don(kb)
    assert tien == [200_000]
    svc = PaymentService(kb.pool)
    kq = await svc.record_payment(
        visit_id=kb.visit_id,
        kind="dich_vu",
        amount=None,
        clinic_patient_id=None,
        identity=kb.le_tan,
        bill_revision=hd.revision,
        method="TRANSFER",
        idempotency_key=_khoa(),
    )
    cid = str(kq["payment_cycle_id"])
    xong = await svc.xac_minh_dien_tu(
        payment_cycle_id=cid,
        visit_id=kb.visit_id,
        kind="dich_vu",
        reference="FT-CHENH-KHAM",
        identity=kb.le_tan,
        so_tien_thuc_nhan=await so_ck(kb.pool, cid),
    )
    assert (xong["can_doi_soat"], list(xong["doi_soat_ly_do"])) == (False, [])


async def test_tien_kham_du_hoan_o_phieu_thu(kb: KichBan) -> None:
    """Trả 300k, tick khám 100k → dư 200k ở ví; hoàn đúng 200k trên phiếu thu."""
    await _luot_kham_xong(kb, 300_000)
    c = await _dich_vu_kham(kb, "Khám rẻ hơn rồi bỏ (thử)", 100_000)
    await _thu(kb)
    svc = PhiKhamService(kb.pool)
    await svc.chon(visit_id=kb.visit_id, ids=[c], identity=kb.bac_si)
    pid = await kb.pool.fetchval(
        "SELECT clinic_patient_id::text FROM visit WHERE visit_id = $1::uuid",
        kb.visit_id,
    )
    assert await _vi(kb.pool, pid) == 200 * K
    async with kb.pool.acquire() as conn:
        ql = await _nguoi(conn, str(kb.le_tan.location_id), "MANAGEMENT")
    # Màn Nợ và ví không hoàn được tiền khám dư: câu báo chỉ đúng chỗ hoàn được.
    with pytest.raises(ConflictError, match="Tiền khám .* ở Thu ngân"):
        await hoan_vi(kb.pool, ql, visit_id=kb.visit_id, ly_do="Khách xin lại")
    dong = await kb.pool.fetchrow(
        "SELECT id::text AS id, payment_cycle_id::text AS phieu"
        "  FROM payment_bill_line WHERE visit_id = $1::uuid",
        kb.visit_id,
    )
    hoan = await HoanTienService(kb.pool).tao(
        identity=ql,
        payment_cycle_id=dong["phieu"],
        visit_id=kb.visit_id,
        kind="dich_vu",
        dong=[{"payment_bill_line_id": dong["id"], "so_luong": "0.666667"}],
        method="CASH",
        reason="Khách xin lại tiền dư",
    )
    assert hoan["amount"] == 200 * K
    # Bỏ tick: khám lại đáng 300k mà chỉ giữ 100k → khách nợ 200k, ví không âm.
    await svc.chon(visit_id=kb.visit_id, ids=[], identity=kb.bac_si)
    assert await _vi(kb.pool, pid) == 0


async def test_bo_tick_kham_khi_vi_da_tra_luot_khac_thi_chan(kb: KichBan) -> None:
    """Như trên nhưng 200k dư đã trả cho lượt khác: bỏ tick kéo tiền ấy về → 409, tick
    và ví giữ nguyên, không để ví âm."""
    ca, ma = await _ca(kb.pool, x=200)
    await _luot_kham_xong(kb, 300_000)
    c = await _dich_vu_kham(kb, "Khám rẻ hơn rồi bỏ (thử)", 100_000)
    await _thu(kb)
    svc = PhiKhamService(kb.pool)
    await svc.chon(visit_id=kb.visit_id, ids=[c], identity=kb.bac_si)
    pid = await kb.pool.fetchval(
        "SELECT clinic_patient_id::text FROM visit WHERE visit_id = $1::uuid",
        kb.visit_id,
    )
    await kb.pool.execute(
        "UPDATE service_type SET gia_mac_dinh = 0 WHERE id = $1::uuid", ca.loai_kham
    )
    v2, _ = await _luot_moi(kb.pool, ca, pid, ma["x"])
    await _tra_vi(kb.pool, ca, v2)
    assert await _vi(kb.pool, pid) == 0
    with pytest.raises(ConflictError, match="(?i)ví"):
        await svc.chon(visit_id=kb.visit_id, ids=[], identity=kb.bac_si)
    assert await _vi(kb.pool, pid) == 0
    assert await kb.pool.fetchval(
        "SELECT count(*) FROM luot_phi_kham WHERE visit_id = $1::uuid"
        " AND bo_luc IS NULL",
        kb.visit_id,
    )


async def test_nguoi_khong_quyen_khong_thay_tien_khach_da_ve(
    pool: asyncpg.Pool,
) -> None:
    ca, ma = await _ca(pool, a=500)
    v, _, _ = await _luot(pool, ca, ma, "nghia_vu")
    await _thu_het(pool, ca, v)
    await _lui_ngay(pool, v)
    assert v in {d["visit_id"] for d in (await da_ve_con_cho(pool, ca.le_tan))["dong"]}
    await pool.execute(
        "UPDATE capability_grant SET revoked_at = now(), revoked_by = staff_id"
        " WHERE clinic_id = $1::uuid AND staff_id = $2::uuid AND revoked_at IS NULL"
        "   AND capability IN ('clinical.order.place', 'payment.service.collect')",
        CLINIC,
        ca.le_tan.staff_id,
    )
    cache.quen(ca.le_tan.clinic_id, ca.le_tan.staff_id)
    ds = await da_ve_con_cho(pool, ca.le_tan)
    assert (ds["co_quyen"], ds["dong"], ds["da_hen"]) == (False, [], [])
    assert ds["duoc_xem"] is False
