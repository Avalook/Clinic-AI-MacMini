"""Sổ doanh thu — ca mặc định M1, M2, mốc bật sổ (M4), ghi một lần, chỉ thêm.

    scripts/test-nhanh.sh src/tests/services/test_so_doanh_thu_db.py

Chín kịch bản KB1–KB9 (lớp ``doanh_thu``) ở ``test_tai_chinh_kb_*_db.py``; đây là
các luật mặc định của mục 2 kế hoạch mà KB không chạm tới.
"""

# ruff: noqa: F811 — fixture pool được import từ bộ test đang có.

from __future__ import annotations

from datetime import UTC, datetime

import asyncpg
import pytest

from clinicai.services.bill_service import hoa_don_con_no
from clinicai.services.hoan_tac_service import HoanTacService
from clinicai.services.luot_kham_service import LuotKhamService
from clinicai.services.payment_service import PaymentService
from clinicai.services.tai_chinh.doc.doanh_thu import doanh_thu_thuan
from clinicai.services.tai_chinh.so_doanh_thu import ghi_chenh_doanh_thu
from tests.chay_nguoi_dua_tin import chay_ben_nhan
from tests.services.test_check_in_lai_sau_hoan_tac_db import CLINIC, pool  # noqa: F401
from tests.services.test_mo_phong_dong_tien_db import _lam_xong
from tests.services.test_tai_chinh_kb_dich_vu_db import (  # noqa: F401
    _ca,
    _lam_truoc_thu_sau,
    _luot,
)
from tests.services.test_thu_tien_xep_phong_mang_sang_db import (
    _benh_nhan,
    _check_in,
    _dung,
    _khoa,
)
from tests.tai_chinh_kb import BEN_NHAN, Ngay, SoKB

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _dong(pool: asyncpg.Pool, visit: str) -> list[tuple[str, str, int]]:
    rows = await pool.fetch(
        "SELECT nguon_loai, loai, so_tien FROM so_doanh_thu"
        " WHERE visit_id = $1::uuid ORDER BY seq",
        visit,
    )
    return [(str(r["nguon_loai"]), str(r["loai"]), int(r["so_tien"])) for r in rows]


async def test_m1_phi_kham_ghi_khi_kham_xong_dao_khi_mo_lai(pool: asyncpg.Pool) -> None:
    """Phí khám 150k chưa thu (chưa tick dịch vụ khám → giá mặc định của loại
    khám): khám xong → ghi 150k; mở lại khám → dòng đảo ngày mở lại; khám xong
    lại → ghi lại. Ngày cũ không đổi."""
    ca = await _dung(pool)
    await pool.execute(
        "UPDATE service_type SET gia_mac_dinh = 150000 WHERE id = $1::uuid",
        ca.loai_kham,
    )
    pid = await _benh_nhan(pool, ca)
    visit = await _check_in(pool, ca, pid, ca.loai_kham)
    con = str(
        await pool.fetchval(
            "SELECT id::text FROM consultation WHERE visit_id = $1::uuid"
            " AND kind = 'PRIMARY'",
            visit,
        )
    )
    so = SoKB(pool, "doanh_thu", CLINIC, pid)
    await so.mo()
    svc = LuotKhamService(pool)
    await svc.start_consultation(consultation_id=con, identity=ca.bac_si)
    await svc.complete_consultation(
        consultation_id=con,
        outcome="NO_SERVICES",
        requirements=None,
        identity=ca.bac_si,
        idempotency_key=_khoa(),
    )
    await so.het_ngay(Ngay(dt=150, no=150))
    await HoanTacService(pool).mo_lai_kham(
        consultation_id=con, identity=ca.bac_si, ly_do="Quên kê đơn", xac_nhan=True
    )
    await so.het_ngay(Ngay(dt=-150, no=0))
    await svc.complete_consultation(
        consultation_id=con,
        outcome="NO_SERVICES",
        requirements=None,
        identity=ca.bac_si,
        idempotency_key=_khoa(),
    )
    await so.het_ngay(Ngay(dt=150, no=150))
    await so.ket_thuc()
    assert [x[:2] for x in await _dong(pool, visit)] == [
        ("exam", "GHI_NHAN"),
        ("exam", "DAO"),
        ("exam", "GHI_NHAN"),
    ]


async def test_m2_lam_truoc_thu_sau_co_giam_gia_la_giam_tru_ngay_thu(
    pool: asyncpg.Pool,
) -> None:
    """Siêu âm 1.200k làm xong chưa thu: ngày làm ghi 1.200k niêm yết. Hôm sau thu,
    giảm 120k: dòng GIAM_TRU −120k ngày thu; ngày làm không đổi."""
    ca, ma = await _ca(pool, sa=1200)
    v, o, so = await _luot(pool, ca, ma, "doanh_thu")
    await _lam_xong(pool, ca, o["sa"])
    await so.het_ngay(Ngay(dt=1200, no=1200))
    async with pool.acquire() as conn:
        hd = await hoa_don_con_no(conn, clinic_id=CLINIC, visit_id=v)
    await PaymentService(pool).record_payment(
        visit_id=v,
        kind="dich_vu",
        amount=None,
        clinic_patient_id=None,
        identity=ca.thu_ngan,
        bill_revision=hd.revision,
        method="CASH",
        idempotency_key=_khoa(),
        discount_type="AMOUNT",
        discount_value=120_000,
        discount_reason="Khách quen",
    )
    await so.het_ngay(Ngay(tien=1080, dt=-120, no=0))
    await so.ket_thuc()
    assert [x[1:] for x in await _dong(pool, v)] == [
        ("GHI_NHAN", 1_200_000),
        ("GIAM_TRU", -120_000),
    ]


async def test_su_kien_toi_hai_lan_va_tinh_lai_khong_ghi_them(
    pool: asyncpg.Pool,
) -> None:
    ca, ma = await _ca(pool, sa=500)
    v, o, so = await _luot(pool, ca, ma, "doanh_thu")
    await _lam_xong(pool, ca, o["sa"])
    await so.het_ngay(Ngay(dt=500, no=500))
    ev = str(
        await pool.fetchval(
            "SELECT su_kien_id::text FROM so_doanh_thu WHERE visit_id = $1::uuid", v
        )
    )
    async with pool.acquire() as conn:
        for su_kien_id in (ev, None):
            assert (
                await ghi_chenh_doanh_thu(
                    conn,
                    clinic_id=CLINIC,
                    visit_ids=[v],
                    luc=datetime.now(UTC),
                    su_kien_id=su_kien_id,
                )
                == 0
            )
    assert len(await _dong(pool, v)) == 1


async def test_luot_truoc_moc_lan_dau_la_dau_ky_khong_vao_doanh_thu(
    pool: asyncpg.Pool,
) -> None:
    """M4: lượt mở trước khi bật sổ, lần đầu bị chạm → dòng DAU_KY (giá trị đang
    có), doanh thu ngày chạm vẫn 0."""
    ca, ma = await _ca(pool, sa=700)
    v, o, so = await _luot(pool, ca, ma, "doanh_thu")
    await pool.execute(
        "UPDATE visit SET created_at = '2000-01-01' WHERE visit_id = $1::uuid", v
    )
    await _lam_xong(pool, ca, o["sa"])
    await chay_ben_nhan(pool, *BEN_NHAN)
    async with pool.acquire() as conn:
        dt = await doanh_thu_thuan(
            conn,
            clinic_id=CLINIC,
            clinic_patient_id=so.pid,
            tu=so.moc[0],
            den=datetime.now(UTC),
        )
    assert dt == 0
    assert await _dong(pool, v) == [("service_order", "DAU_KY", 700_000)]


async def test_so_chi_them(pool: asyncpg.Pool) -> None:
    ca, ma = await _ca(pool, sa=500)
    v, o, so = await _luot(pool, ca, ma, "doanh_thu")
    await _lam_xong(pool, ca, o["sa"])
    await so.het_ngay(Ngay(dt=500, no=500))
    for sql in (
        "UPDATE so_doanh_thu SET so_tien = 1 WHERE visit_id = $1::uuid",
        "DELETE FROM so_doanh_thu WHERE visit_id = $1::uuid",
    ):
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await pool.execute(sql, v)
