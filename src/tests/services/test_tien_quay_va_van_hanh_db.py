"""Bảng tiền ở quầy, tiền lẻ đầu ca, số bấm được cuối ngày, báo cáo vận hành.

scripts/test-nhanh.sh src/tests/services/test_tien_quay_va_van_hanh_db.py
"""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, time, timedelta
from typing import Any

import asyncpg
import pytest
import pytest_asyncio
from pydantic import ValidationError as LoiThan

from clinicai.api.exceptions import ValidationError
from clinicai.api.v1.routers.payment import HoanTacRequest
from clinicai.core.clock import CLINIC_TZ, hom_nay_vn
from clinicai.core.exceptions import SafetyGateError
from clinicai.services import cashier_scope_service
from clinicai.services.bao_cao_cuoi_ngay_service import BaoCaoCuoiNgayService
from clinicai.services.cashier_scope_service import CashierScope
from clinicai.services.report_access_service import gioi_han_theo_quyen
from clinicai.services.tai_chinh.doc import bang_thu_quay as bang
from clinicai.services.tai_chinh.doc import dong_cuoi_ngay
from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien
from clinicai.services.tai_chinh.ghi import tien_le_dau_ca as tien_le
from clinicai.services.van_hanh import mot_ngay
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_luot_kham_service_db import _nguoi
from tests.services.test_mo_phong_dong_tien_db import _lam_xong
from tests.services.test_tai_chinh_bao_cao_db import _thu_giam
from tests.services.test_tai_chinh_kb_dich_vu_db import _ca, _luot, _xac_minh
from tests.services.test_thu_mot_phan_db import _huy, _tra
from tests.services.test_thu_truoc_lam_truoc_tick_db import day_thu_truoc
from tests.services.test_xu_ly_no_db import _quan_ly
from tests.tai_chinh_kb import BEN_NHAN, chay_ben_nhan

pytestmark = [pytest.mark.db, pytest.mark.asyncio]
Kw = dict[str, Any]
XEM: Kw = {"tu": None, "den": None, "ca": None, "co_so": None}
LOC: Kw = {"hinh_thuc": None, "tai_khoan": None, "nguoi": None}


@pytest_asyncio.fixture
async def lam_truoc(pool: asyncpg.Pool) -> AsyncIterator[None]:  # noqa: F811
    async with day_thu_truoc(pool, False):
        yield


async def _hai_nguoi_thu(pool: asyncpg.Pool) -> tuple[Any, dict[str, str], Any]:  # noqa: F811
    """Hai lượt, hai thu ngân: người đầu 780k (giảm 20k), người sau 760k (giảm 40k)."""
    ca, ma = await _ca(pool, a=500, b=300)
    async with pool.acquire() as conn:
        hai = await _nguoi(conn, ca.loc, "CASHIER")
    v1, d1, _ = await _luot(pool, ca, ma, "doanh_thu")
    await _thu_giam(pool, ca, v1, 20_000)
    await _lam_xong(pool, ca, d1["a"])
    v2, _, _ = await _luot(pool, ca, ma, "doanh_thu")
    await _thu_giam(pool, dataclasses.replace(ca, thu_ngan=hai), v2, 40_000)
    await chay_ben_nhan(pool, *BEN_NHAN)
    return ca, d1, hai


async def test_thu_ngan_chi_thay_tien_cua_minh(
    pool: asyncpg.Pool,  # noqa: F811
    lam_truoc: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ca, _, hai = await _hai_nguoi_thu(pool)
    dau = datetime.combine(hom_nay_vn(), time.min, CLINIC_TZ)

    async def cua_minh(_p: Any, identity: Any, **_k: Any) -> CashierScope:
        het = [dau + timedelta(days=1)]
        return CashierScope(identity, [dau], het, actor_id=identity.staff_id)

    monkeypatch.setattr(bang, "pham_vi_doc_so_thu", cua_minh)
    for nguoi, so in ((ca.thu_ngan, 780_000), (hai, 760_000)):
        kq = await bang.bang_thu_quay(pool, nguoi, kind="dich_vu", **XEM)
        assert kq["chi_cua_minh"]
        [b] = kq["bang"]
        assert [d["nguoi_id"] for d in b["dong"]] == [nguoi.staff_id]
        assert b["tong"][-1]["thuc_thu"] == {"so_tien": so, "so_luong": 1}
        # Bấm ô nào ra đủ ô ấy; hỏi tiền của người khác thì rỗng.
        ds = await bang.dong_cua_bang_thu_quay(
            pool, nguoi, kind="dich_vu", o="thuc_thu", **XEM, **LOC
        )
        assert (ds["tong"], len(ds["dong"])) == (so, 1)
        khac = hai.staff_id if nguoi is ca.thu_ngan else ca.thu_ngan.staff_id
        loc = {**LOC, "nguoi": khac}
        ds = await bang.dong_cua_bang_thu_quay(
            pool, nguoi, kind="dich_vu", o="thuc_thu", **XEM, **loc
        )
        assert ds["dong"] == []


async def test_nguoi_khong_truc_khong_xem_khong_ghi_duoc(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    ca, _ = await _ca(pool, a=100)
    with pytest.raises(SafetyGateError):
        await bang.bang_thu_quay(pool, ca.thu_ngan, kind="dich_vu", **XEM)
    ghi: Kw = {"quay": "dich_vu", "ghi_chu": None, "co_so": None}
    with pytest.raises(SafetyGateError):
        await tien_le.ghi_tien_le(pool, ca.thu_ngan, so_tien=500_000, **ghi)


async def test_tien_le_ghi_sua_bo(
    pool: asyncpg.Pool,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ca, _ = await _ca(pool, a=100)
    ngay = hom_nay_vn()
    luc = datetime.combine(ngay, time(18, 30), CLINIC_TZ)
    for noi in (cashier_scope_service, tien_le, bang):
        monkeypatch.setattr(noi, "now_vn", lambda: luc)
    await pool.execute(
        "INSERT INTO work_roster (clinic_id, week_start, work_date, shift, station,"
        " staff_id, staff_name, status) VALUES ($1::uuid, $2, $3, 'FULL', 'T1_THUNGAN',"
        " $4::uuid, 'Trực thử', 'APPROVED')",
        CLINIC,
        ngay - timedelta(days=ngay.weekday()),
        ngay,
        ca.thu_ngan.staff_id,
    )
    ghi: Kw = {"quay": "dich_vu", "ghi_chu": " tờ 10 ", "co_so": None}

    async def dang_dung(ca_xem: str | None) -> list[int]:
        xem = {**XEM, "ca": ca_xem}
        kq = await bang.bang_thu_quay(pool, ca.thu_ngan, kind="dich_vu", **xem)
        assert kq["ghi_tien_le_duoc"] is (ca_xem != "SANG")
        assert all(k["phai_co"] == k["so_tien"] for k in kq["tien_le"])
        return [k["so_tien"] for k in kq["tien_le"]]

    for so, con in ((500_000, [500_000]), (700_000, [700_000]), (None, []), (0, [0])):
        kq = await tien_le.ghi_tien_le(pool, ca.thu_ngan, so_tien=so, **ghi)
        assert kq == {"ca": "TOI", "so_tien": so}
        # Trực cả ngày: xem "Cả ngày" hay đúng ca tối đều thấy; ca sáng thì không.
        for ca_xem in (None, "FULL", "TOI"):
            assert await dang_dung(ca_xem) == con, ca_xem
        assert await dang_dung("SANG") == []
    for sai in (-1, tien_le.TRAN_TIEN_LE + 1):
        with pytest.raises(ValidationError):
            await tien_le.ghi_tien_le(pool, ca.thu_ngan, so_tien=sai, **ghi)
    # Sổ chỉ thêm: không sửa, không xoá được dòng cũ.
    with pytest.raises(asyncpg.PostgresError):
        await pool.execute(
            "UPDATE tien_le_dau_ca SET so_tien = 1 WHERE nguoi = $1::uuid",
            ca.thu_ngan.staff_id,
        )
    # Không phải tiền thu: không có việc tiền nào sinh ra.
    kq = await bang.bang_thu_quay(pool, ca.thu_ngan, kind="dich_vu", **XEM)
    assert kq["bang"] == []


async def test_ngan_keo_theo_tien_that_ca_ca_lam(
    pool: asyncpg.Pool,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tiền lẻ 500k, rồi thu, trả trộn, khách bỏ, hoàn tác: ngăn kéo theo từng bước,
    và quản lý thấy đúng con số thu ngân thấy."""
    ca, ma = await _ca(pool, a=1000)
    dau = datetime.combine(hom_nay_vn(), time.min, CLINIC_TZ)
    het = dau + timedelta(days=1)

    async def cua_minh(_p: Any, identity: Any, **_k: Any) -> CashierScope:
        toi = identity.staff_id if identity is ca.thu_ngan else None
        return CashierScope(identity, [dau], [het], actor_id=toi)

    async def dang_truc(_s: Any, identity: Any, **_k: Any) -> CashierScope:
        return CashierScope(identity, [dau], [het], actor_id=identity.staff_id)

    monkeypatch.setattr(bang, "pham_vi_doc_so_thu", cua_minh)
    truc = cashier_scope_service.CashierScopeService
    monkeypatch.setattr(truc, "authorize_active", dang_truc)
    ql = await _quan_ly(pool, ca)

    async def phai_co() -> int | None:
        so: list[int | None] = []
        for nguoi in (ca.thu_ngan, ql):
            kq = await bang.bang_thu_quay(pool, nguoi, kind="dich_vu", **XEM)
            cua = [k for k in kq["tien_le"] if k["nguoi_id"] == ca.thu_ngan.staff_id]
            so.append(cua[0]["phai_co"] if cua else None)
        assert so[0] == so[1]
        return so[0]

    assert await phai_co() is None
    ghi: Kw = {"quay": "dich_vu", "ghi_chu": None, "co_so": None}
    await tien_le.ghi_tien_le(pool, ca.thu_ngan, so_tien=500_000, **ghi)
    assert await phai_co() == 500_000

    v1, _, _ = await _luot(pool, ca, ma, "dong_tien")
    p1 = await _tra(pool, ca, v1)
    assert await phai_co() == 1_500_000
    await _huy(pool, ca, v1, p1)
    assert await phai_co() == 500_000

    # Trả trộn: tiền mặt vào ngăn ngay, chuyển khoản về không làm ngăn kéo đổi.
    v2, _, _ = await _luot(pool, ca, ma, "dong_tien")
    tron = [
        {"hinh_thuc": "CASH", "so_tien": 300_000, "khach_dua": 300_000},
        {"hinh_thuc": "TRANSFER", "so_tien": 700_000},
    ]
    p2 = await _tra(pool, ca, v2, phan=tron)
    assert await phai_co() == 800_000
    await _xac_minh(pool, ca, v2, p2)
    assert await phai_co() == 800_000
    await tien_le.ghi_tien_le(pool, ca.thu_ngan, so_tien=200_000, **ghi)
    assert await phai_co() == 500_000
    await tien_le.ghi_tien_le(pool, ca.thu_ngan, so_tien=None, **ghi)
    assert await phai_co() is None


async def test_ngan_keo_chi_cong_tien_mat_dung_nguoi_dung_ca() -> None:
    ngay = hom_nay_vn()

    def viec(so: int, gio: int, **k: Any) -> SuViecTien:
        goc: Kw = {
            "loai": "THU",
            "luc": datetime.combine(ngay, time(gio), CLINIC_TZ),
            "so_tien": so,
            "hinh_thuc": "CASH",
            "tai_khoan_id": None,
            "payment_cycle_id": "p1",
            "refund_id": None,
            "visit_id": "v",
            "kind": "dich_vu",
            "boi": "A",
            "co_so": None,
        }
        return SuViecTien(**{**goc, **k})

    ds = [
        viec(300, 18),
        viec(-50, 19, loai="HOAN", refund_id="r1", payment_cycle_id=None),
        viec(900, 18, hinh_thuc="TRANSFER"),
        viec(70, 9),
        viec(40, 18, boi="B", payment_cycle_id="p2"),
    ]
    le = [{"nguoi_id": "A", "ngay": ngay, "ca": "TOI", "so_tien": 500}]
    [k] = bang.ngan_keo(le, ds, {"p1": "A", "p2": "B"}, {ngay: None})
    assert (k["thuc_thu_tien_mat"], k["phai_co"]) == (250, 750)


async def test_so_bam_duoc_cua_bao_cao_cuoi_ngay_khop(
    pool: asyncpg.Pool,  # noqa: F811
    lam_truoc: None,
) -> None:
    ca, _, hai = await _hai_nguoi_thu(pool)
    async with pool.acquire() as conn:
        ql = await _nguoi(conn, ca.loc, "MANAGEMENT")
    bc = await BaoCaoCuoiNgayService(pool).bao_cao(identity=ql)

    async def tong(**k: Any) -> int:
        t = {**LOC, "loai": None, "o": "thuc_thu", **k}
        ds = await dong_cuoi_ngay.dong_tien_cuoi_ngay(pool, ql, **XEM, **t)
        return int(ds["tong"])

    assert await tong() == bc["tong"]["thuc_thu"]
    for n in bc["theo_loai"]:
        assert await tong(loai=n["ma"]) == n["thuc_thu"]
    for n in bc["theo_hinh_thuc"]:
        assert await tong(hinh_thuc=n["ma"]) == n["thuc_thu"]
    for n in bc["theo_tai_khoan"]:
        o = {"hinh_thuc": "TRANSFER", "tai_khoan": n["id"] or ""}
        assert await tong(**o) == n["thuc_thu"]
    dv = next(b for b in bc["theo_thu_ngan"] if b["loai"] == "dich_vu")
    cua = {d["nguoi_id"]: d["o"][-1]["thuc_thu"]["so_tien"] for d in dv["dong"]}
    assert (cua[ca.thu_ngan.staff_id], cua[hai.staff_id]) == (780_000, 760_000)
    assert await tong(loai="dich_vu", nguoi=hai.staff_id) == 760_000
    no = await dong_cuoi_ngay.no_thu_duoc_cuoi_ngay(pool, ql, **XEM)
    assert no["bi_cat"] or len(no["dong"]) == bc["dem_no"]["no_thu_duoc"]
    with pytest.raises(SafetyGateError):
        t = {**LOC, "loai": None, "o": "thuc_thu"}
        await dong_cuoi_ngay.dong_tien_cuoi_ngay(pool, ca.le_tan, **XEM, **t)


async def test_tien_tung_thu_ngan_chi_cho_nguoi_xem_day_du() -> None:
    bc = {"tong": 1, "tai_chinh": 1, "theo_thu_ngan": 1, "dem_no": 1}
    it = {"legacy": True, "tai_chinh": True, "tai_chinh_day_du": False}
    assert set(gioi_han_theo_quyen(bc, it)) == {"tong"}
    assert set(gioi_han_theo_quyen(bc, {**it, "tai_chinh_day_du": True})) == set(bc)


async def test_hoan_tac_bat_buoc_ly_do() -> None:
    phieu = {"payment_cycle_id": str(uuid.uuid4())}
    kq = HoanTacRequest.model_validate({**phieu, "ly_do": "thu nhầm"})
    assert kq.ly_do == "thu nhầm"
    for rac in ({}, {"ly_do": ""}, {"ly_do": "   "}, {"ly_do": None}):
        with pytest.raises(LoiThan):
            HoanTacRequest.model_validate({**phieu, **rac})


async def test_bao_cao_van_hanh_so_khop_danh_sach(
    pool: asyncpg.Pool,  # noqa: F811
    lam_truoc: None,
) -> None:
    """Bấm số nào ra đúng ngần ấy khách; một lượt mới vào đúng hàng, đúng bác sĩ."""
    ca, ma = await _ca(pool, a=500, b=300)
    async with pool.acquire() as conn:
        ql = await _nguoi(conn, ca.loc, "MANAGEMENT")
    hoi: Kw = {"ngay": None, "co_so": ca.loc}
    truoc = await mot_ngay.bao_cao_van_hanh(pool, ql, **hoi)
    visit, don, _ = await _luot(pool, ca, ma, "doanh_thu")
    await _lam_xong(pool, ca, don["a"])
    await pool.execute(
        "INSERT INTO tuong_tac_cskh (clinic_id, clinic_patient_id, appointment_id,"
        " loai, kenh, ket_qua, nhan_vien_staff_id) SELECT clinic_id,"
        " clinic_patient_id, appointment_id, 'XAC_NHAN_LICH', 'GOI', 'DA_LIEN_HE',"
        " $2::uuid FROM visit WHERE visit_id = $1::uuid AND appointment_id IS NOT NULL",
        visit,
        ca.le_tan.staff_id,
    )
    bc = await mot_ngay.bao_cao_van_hanh(pool, ql, **hoi)

    def so(b: Kw, bang_: str, ma_hang: str) -> int:
        return next(int(h["so"]["tong"]) for h in b[bang_] if h["ma"] == ma_hang)

    assert so(bc, "trong_ca", "da_den") == so(truoc, "trong_ca", "da_den") + 1
    theo_ca = [h["so"]["tong"] for h in bc["theo_ca"]]
    assert sum(theo_ca) == so(bc, "trong_ca", "da_den")
    assert sum(b["tong"] for b in bc["bac_si_ca"]) == so(bc, "trong_ca", "da_den")
    for bang_ in ("truoc_ca", "trong_ca", "theo_ca", "tra_ket_qua"):
        for h in bc[bang_]:
            for c, n in h["so"].items():
                cot = None if c == "tong" else c
                ds = await mot_ngay.khach_cua_o(pool, ql, hang=h["ma"], cot=cot, **hoi)
                assert len(ds) == n, (h["ma"], c)
    dv = {d["dich_vu"]: d for d in bc["bac_si_dich_vu"] if ma["a"] in d["dich_vu"]}
    [a] = dv.values()
    assert (a["chi_dinh"], a["thuc_hien"]) == (1, 1)
    # Đầu vào rác không ném: ngày rác = hôm nay, cơ sở rác và hàng lạ = rỗng.
    for rac in ("", "2026-13-45", "\x00", "abc"):
        kq = await mot_ngay.bao_cao_van_hanh(pool, ql, ngay=rac, co_so="rác")
        assert kq["ngay"] == hom_nay_vn() and so(kq, "trong_ca", "da_den") == 0
    assert await mot_ngay.khach_cua_o(pool, ql, hang="la", cot=None, **hoi) == []


async def test_lich_doi_ngay_van_o_ngay_cu(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Lịch dời sang ngày khác: ngày cũ đếm là chuyển lịch, ngày mới đếm là lịch."""
    ca, _ = await _ca(pool, a=100)
    async with pool.acquire() as conn:
        ql = await _nguoi(conn, ca.loc, "MANAGEMENT")
    ngay = hom_nay_vn() + timedelta(days=400 + uuid.uuid4().int % 300)
    moi = datetime.combine(ngay + timedelta(days=1), time(18), CLINIC_TZ)
    cu = moi - timedelta(days=1)
    pid = await pool.fetchval(
        "INSERT INTO patient (clinic_id, patient_code, full_name, location_id)"
        " VALUES ($1::uuid, $2, 'BN thử dời lịch', $3::uuid)"
        " RETURNING clinic_patient_id",
        CLINIC,
        f"DL-{uuid.uuid4().hex[:8]}",
        ca.loc,
    )
    lich = await pool.fetchval(
        "INSERT INTO appointment (clinic_id, clinic_patient_id, location_id,"
        " service_type_id, slot_start, slot_end, status, is_walkin)"
        " VALUES ($1::uuid, $2, $3::uuid, $4::uuid, $5, $6, 'CONFIRMED', false)"
        " RETURNING id",
        CLINIC,
        pid,
        ca.loc,
        ca.loai_kham,
        moi,
        moi + timedelta(minutes=15),
    )
    await pool.execute(
        "INSERT INTO appointment_doi_lich (clinic_id, appointment_id, tu_bat_dau,"
        " tu_ket_thuc, den_bat_dau, den_ket_thuc, doi_boi_staff_id)"
        " VALUES ($1::uuid, $2, $3, $4, $5, $6, $7::uuid)",
        CLINIC,
        lich,
        cu,
        cu + timedelta(minutes=15),
        moi,
        moi + timedelta(minutes=15),
        ca.le_tan.staff_id,
    )

    async def co(ngay_xem: Any, hang: str) -> bool:
        ds = await mot_ngay.khach_cua_o(
            pool, ql, ngay=ngay_xem.isoformat(), co_so=ca.loc, hang=hang, cot=None
        )
        return str(lich) in {k["id"] for k in ds}

    assert await co(cu.date(), "moi_bo") and not await co(cu.date(), "chot")
    assert await co(moi.date(), "chot") and not await co(moi.date(), "moi_bo")
