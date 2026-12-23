"""Dòng tiền một luật trên DB thật — phần SQL của ``tai_chinh/doc/dong_tien``.

    scripts/test-nhanh.sh src/tests/services/test_tai_chinh_dong_tien_db.py

Luật từng lần thu đã kiểm thuần ở ``tests/unit/test_dong_tien_mot_luat.py``; ở đây
kiểm đọc đúng sổ: đổi hình thức qua lệnh thật, CK chờ bị huỷ, lọc khách, khoảng rỗng.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import Any

import asyncpg
import pytest

from clinicai.services.cashier_board_service import CashierBoardService
from clinicai.services.doi_hinh_thuc_service import DoiHinhThucService
from clinicai.services.hoan_tac_service import HoanTacService
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.payment_service import PaymentService
from clinicai.services.quay_thu_service import QuayThuService
from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien, su_viec_tien
from tests.services.test_check_in_lai_sau_hoan_tac_db import CLINIC, pool  # noqa: F401
from tests.services.test_mo_phong_dong_tien_db import _thu
from tests.services.test_tai_chinh_kb_dich_vu_db import (  # noqa: F401
    _ca,
    _lam_truoc_thu_sau,
    _luot,
)
from tests.tai_chinh_kb import _gio

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


def _theo_ht(ds: Iterable[SuViecTien]) -> dict[str | None, int]:
    o: dict[str | None, int] = {}
    for s in ds:
        o[s.hinh_thuc] = o.get(s.hinh_thuc, 0) + s.so_tien
    return {k: v for k, v in o.items() if v}


async def _doc(
    pool: asyncpg.Pool,  # noqa: F811
    pid: str | None,
    tu: datetime,
    den: datetime,
) -> list[SuViecTien]:
    async with pool.acquire() as conn:
        return await su_viec_tien(
            conn, clinic_id=CLINIC, tu=tu, den=den, clinic_patient_id=pid
        )


async def test_doi_hinh_thuc_hom_sau_qua_lenh_that(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, ma = await _ca(pool, sa=500)
    v, _, so = await _luot(pool, ca, ma, "dong_tien")
    cid = await _thu(pool, ca, v)
    m1 = await _gio(pool)
    await DoiHinhThucService(pool).doi(
        identity=ca.thu_ngan,
        payment_cycle_id=cid,
        hinh_thuc="TRANSFER",
        hinh_thuc_cu="CASH",
        reference="FT-DOI-1",
        ly_do="Khách chuyển khoản, bấm nhầm",
    )
    m2 = await _gio(pool)
    assert _theo_ht(await _doc(pool, so.pid, so.moc[0], m1)) == {"CASH": 500_000}
    hom_sau = await _doc(pool, so.pid, m1, m2)
    assert _theo_ht(hom_sau) == {"CASH": -500_000, "TRANSFER": 500_000}
    assert {s.loai for s in hom_sau} == {"DOI_HINH_THUC"}
    # Mở lại ngày thu sau khi đã đổi: vẫn tiền mặt.
    assert _theo_ht(await _doc(pool, so.pid, so.moc[0], m1)) == {"CASH": 500_000}


async def test_ck_cho_bi_huy_khong_la_tien(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, ma = await _ca(pool, sa=700)
    v, _, so = await _luot(pool, ca, ma, "dong_tien")
    cid = await _thu(pool, ca, v, method="TRANSFER")
    assert await _doc(pool, so.pid, so.moc[0], await _gio(pool)) == []
    await PaymentService(pool).huy_cho_xac_minh(
        payment_cycle_id=cid,
        visit_id=v,
        kind="dich_vu",
        reason="Khách không chuyển khoản",
        identity=ca.thu_ngan,
    )
    assert await _doc(pool, so.pid, so.moc[0], await _gio(pool)) == []


async def test_loc_theo_khach_va_khoang_rong(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, ma = await _ca(pool, sa=300)
    v1, _, a = await _luot(pool, ca, ma, "dong_tien")
    v2, _, b = await _luot(pool, ca, ma, "dong_tien")
    c1, c2 = await _thu(pool, ca, v1), await _thu(pool, ca, v2)
    den = await _gio(pool)
    assert {s.payment_cycle_id for s in await _doc(pool, a.pid, a.moc[0], den)} == {c1}
    ca_hai = {s.payment_cycle_id for s in await _doc(pool, None, a.moc[0], den)}
    assert {c1, c2} <= ca_hai, "không lọc khách thì thấy cả hai"
    assert await _doc(pool, None, den, den) == []
    assert await _doc(pool, None, den, a.moc[0]) == []
    assert b.pid != a.pid


async def test_huy_that_va_o_lich_su_quay(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Huỷ phiếu qua lệnh thật: dòng tiền +thu −huỷ; màn Lịch sử thu (chặng 1b-B)
    lấy đúng số đó, và 4 ô tổng = cộng các dòng khách đang hiện."""
    ca, ma = await _ca(pool, sa=400)
    v, _, so = await _luot(pool, ca, ma, "dong_tien")
    cid = await _thu(pool, ca, v)
    await PaymentService(pool).void_payment(
        payment_cycle_id=cid,
        visit_id=v,
        kind="dich_vu",
        reason="Thu nhầm khách",
        identity=ca.thu_ngan,
    )
    ds = await _doc(pool, so.pid, so.moc[0], await _gio(pool))
    assert [(s.loai, s.so_tien) for s in ds] == [("THU", 400_000), ("HUY", -400_000)]

    kq = await QuayThuService(pool).lich_su(identity=ca.thu_ngan, kind="dich_vu")
    (g,) = [g for g in kq["khach"] if g["visit_id"] == v]
    assert (g["tong_goc"], g["tong_hoan"], g["con_lai"]) == (400_000, 400_000, 0)
    t = kq["tong"]
    assert t["tong_thu"] == sum(g["tong_goc"] for g in kq["khach"])
    assert t["hoan"] == sum(g["tong_hoan"] for g in kq["khach"])
    # ≤ chứ không =: phiếu kiểu cũ (trước CP2, hình thức NULL — vd bài của
    # test_xem_luot_db chạy cùng worker) vào Tổng thu mà không vào ô nào, như bản
    # cũ `tong_lich_su`. Khi chạy riêng bài này thì hai vế bằng nhau.
    assert t["tien_mat"] + t["chuyen_khoan"] <= t["tong_thu"]


async def test_lich_su_quay_o_tong_chi_phieu_dang_hien(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Soát 1b-B: ô tổng chỉ cộng phiếu đang hiện. Lọc theo mã phiếu của chính bài
    → TM + CK = Tổng thu (chặt); CK chờ chưa vào ô; lọc hình thức khác hoặc sổ
    của người khác (``scope_actor``) → phiếu biến khỏi dòng lẫn ô."""
    ca, ma = await _ca(pool, sa=300)
    v1, _, _ = await _luot(pool, ca, ma, "dong_tien")
    v2, _, _ = await _luot(pool, ca, ma, "dong_tien")
    c1 = await _thu(pool, ca, v1)
    c2 = await _thu(pool, ca, v2, method="TRANSFER")
    svc = QuayThuService(pool)

    async def _xem(cid: str, **kw: Any) -> tuple[list[str], dict[str, int]]:
        kq = await svc.lich_su(
            identity=ca.thu_ngan, kind="dich_vu", tim=f"PT-{cid[:8]}", **kw
        )
        return [g["visit_id"] for g in kq["khach"]], kq["tong"]

    dong, t = await _xem(c1)
    assert dong == [v1]
    assert t["tong_thu"] == 300_000
    assert t["tien_mat"] + t["chuyen_khoan"] == t["tong_thu"]
    _, t = await _xem(c2)
    assert (t["tong_thu"], t["chuyen_khoan"]) == (0, 0), "CK chờ: tiền chưa về"
    assert await _xem(c1, hinh_thuc="TRANSFER") == ([], {**t, "tong_thu": 0})
    nguoi_khac = await _xem(c1, scope_actor=ca.bac_si.staff_id)
    assert nguoi_khac[0] == [] and nguoi_khac[1]["tong_thu"] == 0
    cua_minh = await _xem(c1, scope_actor=ca.thu_ngan.staff_id)
    assert cua_minh[0] == [v1] and cua_minh[1]["tong_thu"] == 300_000


async def test_loc_co_so_va_cach_ly_phong_kham(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, ma = await _ca(pool, sa=300)
    v, _, so = await _luot(pool, ca, ma, "dong_tien")
    cid = await _thu(pool, ca, v)
    den = await _gio(pool)
    co_so = await pool.fetchval(
        "SELECT coalesce(v.location_id, a.location_id)::text FROM visit v"
        " LEFT JOIN appointment a ON a.id = v.appointment_id"
        " WHERE v.visit_id = $1::uuid",
        v,
    )
    assert co_so is not None, "dựng ca: lượt phải có cơ sở"
    khac = str(uuid.uuid4())

    async def _ids(clinic: str, cs: str | None) -> set[str]:
        async with pool.acquire() as conn:
            return {
                s.payment_cycle_id
                for s in await su_viec_tien(
                    conn, clinic_id=clinic, tu=so.moc[0], den=den, co_so=cs
                )
            }

    assert cid in await _ids(CLINIC, co_so)
    assert cid not in await _ids(CLINIC, khac), "cơ sở khác không thấy"
    assert await _ids(khac, None) == set(), "phòng khám khác không thấy gì"


async def test_tab_giao_dich_thuc_thu_tru_hoan_qua_lenh_that(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    """Tab Giao dịch (1b-C): thu 400k tiền mặt → ô thực thu +400k; bỏ chỉ định rồi
    hoàn tiền thừa tiền mặt (lệnh thật) → ô về như trước khi thu. Trước 1b-C màn
    tự cộng mọi lần thu PAID, không trừ hoàn."""
    ca, ma = await _ca(pool, sa=400)
    v, don, _so = await _luot(pool, ca, ma, "dong_tien")
    svc = CashierBoardService(pool)

    async def _thuc() -> int:
        kq = await svc.giao_dich(
            identity=ca.thu_ngan, tu=None, den=None, kind="dich_vu"
        )
        return int(kq["thuc_thu"])

    truoc = await _thuc()
    await _thu(pool, ca, v)
    assert await _thuc() - truoc == 400_000
    await HoanTacService(pool).huy_chi_dinh(
        order_id=don["sa"], identity=ca.bac_si, xac_nhan=True, ly_do="Khách đổi ý"
    )
    await HoanTienService(pool).hoan_tien_thua(identity=ca.thu_ngan, visit_id=v)
    trang_thai = await pool.fetchval(
        "SELECT status FROM payment_refund WHERE visit_id = $1::uuid", v
    )
    assert trang_thai == "COMPLETED", "hoàn tiền mặt chi ngay"
    assert await _thuc() == truoc, "đã hoàn đủ → lượt này góp 0đ vào ô"
