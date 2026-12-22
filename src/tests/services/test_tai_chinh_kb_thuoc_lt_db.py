"""KB8 thuốc, KB9 liệu trình — tiền theo ngày (``docs/KE-HOACH-TAI-CHINH.md`` mục 7).

    scripts/test-nhanh.sh src/tests/services/test_tai_chinh_kb_thuoc_lt_db.py

Khung kiểm: ``tests/tai_chinh_kb.py``. Số trong ``Ngay(...)`` là nghìn đồng.
"""

# ruff: noqa: F811 — fixture pool / q / co được import từ bộ test đang có.

from __future__ import annotations

import uuid

import asyncpg
import pytest

from clinicai.events.catalogue import DichVuDaXong
from clinicai.events.emit import HE_THONG, emit_event
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.pharmacy_service import PharmacyService
from tests.services.test_khach_tra_thuoc_db import _tra
from tests.services.test_kho_quay_db import Co, _don, _nhap_kho, co  # noqa: F401
from tests.services.test_lieu_trinh_db import (
    LT,
    _khoa,
    chi_dinh,
    doc,
    dung_ca,
    lam_xong,
    luot,
)
from tests.services.test_lieu_trinh_tien_db import khoi, lt_da_tra_truoc
from tests.services.test_luot_kham_service_db import CLINIC
from tests.services.test_tien_thuoc_cp1_db import Quay, q  # noqa: F401
from tests.services.test_tien_thuoc_cp3_db import _thu
from tests.services.test_tien_thuoc_cp5_db import _hoan
from tests.tai_chinh_kb import THEO_LOP, Ngay, SoKB

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _giao_tay(monkeypatch: pytest.MonkeyPatch) -> None:
    # Như bộ test khách trả thuốc: giao tay sau khi thu, không chặn vì kho.
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "0")
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0")


async def _xong_buoi(ca: LT, visit: str, order: str) -> None:
    await lam_xong(ca, order)
    async with ca.pool.acquire() as conn:
        await emit_event(
            conn,
            ten="service.completed",
            clinic_id=CLINIC,
            aggregate_id=order,
            aggregate_version=1,
            payload=DichVuDaXong(
                visit_id=visit,
                service_order_id=order,
                attempt_id=str(uuid.uuid4()),
                attempt_no=1,
                execution_revision=1,
            ),
            boi=HE_THONG,
        )


@THEO_LOP
async def test_kb8_thu_thuoc_hom_sau_khach_tra_qua_phieu_kho(co: Co, lop: str) -> None:
    """Thu 5 viên x 100k = 500k, giao. Hôm sau khách trả 2 viên ở Kho → Nhập
    thuốc: giảm trừ 200k ngày trả, 200k vào ví (hôm nay ``tien_hoan_thuoc`` chưa
    vào sổ nào — kế hoạch mục 3.2)."""
    pool = co.q.pool
    rx, drug = await _don(co, 5)
    await pool.execute(
        "UPDATE drug_catalog SET unit_price = 100000 WHERE id = $1::uuid", drug
    )
    pid = str(
        await pool.fetchval(
            "SELECT clinic_patient_id::text FROM visit WHERE visit_id = $1::uuid",
            co.q.visit_id,
        )
    )
    so = SoKB(pool, lop, CLINIC, pid)
    await so.mo()
    lo = await _nhap_kho(co, drug, 20)
    await _thu(co.q)
    await PharmacyService(pool).cap_phat(
        identity=co.ds, prescription_id=rx, drug_batch_id=lo, so_luong=5
    )
    assert (
        await pool.fetchval(
            "SELECT line_total FROM payment_bill_line WHERE source_id = $1", rx
        )
        == 500_000
    ), "dựng ca: tiền thuốc phải là 500k"
    await so.het_ngay(Ngay(tien=500, dt=500))
    txn = await pool.fetchval(
        "SELECT id::text FROM inventory_txn WHERE ref_id = $1::uuid"
        " AND txn_type = 'DISPENSE'",
        rx,
    )
    await _tra(co, {"txn": str(txn), "khach": pid}, 2)
    await so.het_ngay(Ngay(dt=-200, vi=200))
    await so.ket_thuc()


@pytest.mark.parametrize(
    ("so_vien", "ngay_3"),
    [(2, Ngay(tien=-200, vi=0)), (5, Ngay(tien=-500, dt=-300, vi=0))],
    ids=["hoan-dung-phan-tra", "hoan-ca-phieu"],
)
@THEO_LOP
async def test_kb8_quay_hoan_tien_thuoc_khach_da_tra(
    co: Co, lop: str, so_vien: int, ngay_3: Ngay
) -> None:
    """Sau khi khách trả 2/5 viên, quầy hoàn tiền: tiền ra khỏi ví, không trừ doanh
    thu lần nữa và ví không còn khoản đã trả lại khách."""
    pool = co.q.pool
    rx, drug = await _don(co, 5)
    await pool.execute(
        "UPDATE drug_catalog SET unit_price = 100000 WHERE id = $1::uuid", drug
    )
    pid = str(
        await pool.fetchval(
            "SELECT clinic_patient_id::text FROM visit WHERE visit_id = $1::uuid",
            co.q.visit_id,
        )
    )
    so = SoKB(pool, lop, CLINIC, pid)
    await so.mo()
    lo = await _nhap_kho(co, drug, 20)
    lan = (await _thu(co.q))["payment_cycle_id"]
    await PharmacyService(pool).cap_phat(
        identity=co.ds, prescription_id=rx, drug_batch_id=lo, so_luong=5
    )
    await so.het_ngay(Ngay(tien=500, dt=500))
    txn = await pool.fetchval(
        "SELECT id::text FROM inventory_txn WHERE ref_id = $1::uuid"
        " AND txn_type = 'DISPENSE'",
        rx,
    )
    await _tra(co, {"txn": str(txn), "khach": pid}, 2)
    await so.het_ngay(Ngay(dt=-200, vi=200))
    await _hoan(co.q, lan, so_vien)
    await so.het_ngay(ngay_3)
    await so.ket_thuc()


@THEO_LOP
async def test_kb9_lieu_trinh_tra_truoc_lam_hai_buoi_roi_dung(
    pool: asyncpg.Pool, lop: str
) -> None:
    """5 buổi x 600k trả trước; làm 2 buổi (mỗi buổi một ngày); dừng; hôm sau
    hoàn 3 buổi còn lại.

    Bước "làm xong buổi": chỉ định của bộ test liệu trình chưa xếp phòng nên lệnh
    làm xong thật không chạy được; ``_xong_buoi`` đặt trạng thái như ``lam_xong``
    rồi phát đúng sự kiện ``service.completed`` mà lệnh thật phát — sổ doanh thu
    nghe sự kiện, không đọc cột lúc ghi."""
    ca = await dung_ca(pool, gia=600_000)
    so = SoKB(ca.pool, lop, CLINIC, ca.khach)
    await so.mo()
    lt, cyc = await lt_da_tra_truoc(ca, 5, 5)
    await so.het_ngay(Ngay(tien=3000, nt=3000))
    for con in (2400, 1800):
        v = await luot(ca, dieu_tri=True)
        await _xong_buoi(ca, v, await chi_dinh(ca, v))
        await so.het_ngay(Ngay(dt=600, nt=con))
    hien = await doc(ca, lt["id"])
    kq = await ca.svc.dung(
        identity=ca.bac_si,
        lieu_trinh_id=lt["id"],
        expected_revision=hien["revision"],
        ly_do="Khách chuyển viện",
        idempotency_key=_khoa(),
    )
    assert kq["lieu_trinh"]["con_tra_truoc"] == 3, "dựng ca: còn 3 buổi đã trả"
    await so.het_ngay(Ngay(nt=0, vi=1800))
    (dong,) = (await khoi(ca, v, lt["id"]))["dong_hoan_duoc"]
    assert dong["payment_cycle_id"] == cyc
    await HoanTienService(ca.pool).tao(
        identity=ca.thu_ngan,
        payment_cycle_id=cyc,
        visit_id=dong["visit_id"],
        kind="dich_vu",
        dong=[{"payment_bill_line_id": dong["payment_bill_line_id"], "so_luong": 3}],
        method="CASH",
        reason="Khách dừng liệu trình",
    )
    await so.het_ngay(Ngay(tien=-1800, vi=0))
    await so.ket_thuc()
