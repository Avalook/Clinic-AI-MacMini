"""Màn Báo cáo tài chính: số trên màn cộng khớp danh sách mở ra từ nó.

scripts/test-nhanh.sh src/tests/services/test_tai_chinh_bao_cao_db.py
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Any

import asyncpg
import pytest
import pytest_asyncio

from clinicai.api.exceptions import ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.api.v1.routers import tai_chinh_bao_cao as cua
from clinicai.core.exceptions import SafetyGateError
from clinicai.services.tai_chinh.doc.da_chot import gia_sau_giam
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    pool,
)
from tests.services.test_luot_kham_service_db import _nguoi
from tests.services.test_mo_phong_dong_tien_db import _lam_xong, _thu
from tests.services.test_tai_chinh_kb_dich_vu_db import _bo, _ca, _luot
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca
from tests.services.test_thu_truoc_lam_truoc_tick_db import day_thu_truoc
from tests.tai_chinh_kb import BEN_NHAN, chay_ben_nhan

RAC = [None, "", "abc", "2026-13-45", "\x00"]


@pytest_asyncio.fixture
async def lam_truoc(pool: asyncpg.Pool) -> AsyncIterator[None]:  # noqa: F811
    async with day_thu_truoc(pool, False):
        yield


async def _quan_ly(pool: asyncpg.Pool, ca: Ca) -> dict[str, Any]:  # noqa: F811
    async with pool.acquire() as conn:
        ql = await _nguoi(conn, ca.loc, "MANAGEMENT")
    return {"identity": ql, "pool": pool, "tu": None, "den": None}


async def _kiem_khop(kw: dict[str, Any]) -> cua.BaoCaoTaiChinh:
    """Mọi con số bấm được = tổng danh sách mở ra; tổng theo dịch vụ = doanh thu."""
    bc = await cua.xem_bao_cao_tai_chinh(**kw)
    tong = bc.doanh_thu.tong
    assert bc.khop_dich_vu
    for o in ("gop", "giam_tru", "thuan"):
        assert sum(getattr(d, o) for d in bc.theo_dich_vu) == getattr(tong, o)
    for d in bc.theo_dich_vu:
        ds = await cua.xem_dong_cua_dich_vu(khoa=d.khoa, **kw)
        assert (ds.tong, ds.ten) == (d.thuan, d.ten)
    for moc in ("dau", "cuoi"):
        for o, so in getattr(bc.nghia_vu, moc).model_dump().items():
            nv = await cua.xem_khach_nghia_vu(o=o, moc=moc, **kw)
            assert nv.tong == so, (moc, o)
            assert nv.bi_cat or sum(k.so_tien for k in nv.dong) == so
            for k in nv.dong:
                assert sum(p.so_tien for p in k.cac_phan) == k.so_tien
    for o, so in bc.dong_tien.model_dump().items():
        t = await cua.xem_dong_cua_o_tien(o=o, hinh_thuc=None, tai_khoan=None, **kw)
        assert abs(t.tong) == abs(so), o
    for h in bc.theo_hinh_thuc:
        t = await cua.xem_dong_cua_o_tien(
            o="thuc_thu", hinh_thuc=h.ma, tai_khoan=None, **kw
        )
        assert t.tong == h.thuc_thu
    return bc


@pytest.mark.db
@pytest.mark.asyncio
async def test_so_tren_man_khop_dong_nguon(
    pool: asyncpg.Pool,  # noqa: F811
    lam_truoc: None,
) -> None:
    ca, ma = await _ca(pool, a=500, b=300, c=200)
    visit, don, _ = await _luot(pool, ca, ma, "doanh_thu")
    kw = await _quan_ly(pool, ca)
    khoa = {t: f"DICH_VU:dv:{m}" for t, m in ma.items()}

    await _lam_xong(pool, ca, don["a"])  # a làm xong, b và c mới chốt
    await chay_ben_nhan(pool, *BEN_NHAN)
    dv = {d.khoa: d for d in (await _kiem_khop(kw)).theo_dich_vu}
    assert (dv[khoa["a"]].thuan, dv[khoa["a"]].so_lan) == (500_000, 1)
    # Đã chốt, chưa làm: KHÔNG phải doanh thu.
    assert khoa["b"] not in dv and khoa["c"] not in dv
    chot = await cua.xem_da_chot(**kw)
    moi = {d.id: d.so_tien for d in chot.chot_moi.dong}
    chua = {d.id: d.so_tien for d in chot.chua_lam.dong}
    assert {moi[don[t]] for t in "abc"} == {500_000, 300_000, 200_000}
    assert don["a"] not in chua
    assert (chua[don["b"]], chua[don["c"]]) == (300_000, 200_000)

    # Thu cả ba rồi bỏ c: tiền c về ví khách; c vẫn là "chốt trong kỳ", hết "chưa làm".
    await _thu(pool, ca, visit)
    await _bo(pool, ca, don["c"])
    await chay_ben_nhan(pool, *BEN_NHAN)
    bc = await _kiem_khop(kw)
    assert khoa["b"] not in {d.khoa for d in bc.theo_dich_vu}
    chot = await cua.xem_da_chot(**kw)
    c = next(d for d in chot.chot_moi.dong if d.id == don["c"])
    assert (c.so_tien, c.tinh_trang) == (200_000, "Đã huỷ / không làm")
    assert don["c"] not in {d.id for d in chot.chua_lam.dong}

    # Nguồn dò không ra danh mục vẫn có chỗ — không dòng sổ nào rơi khỏi tổng (AC13).
    for loai, nhom, nguon in (
        ("exam", "KHAM", f"exam-{visit}-kb"),
        ("prescription", "THUOC", "khong-phai-uuid"),
        ("vat_tu", "VAT_TU", str(uuid.uuid4())),
        ("phu_thu", "DICH_VU", str(uuid.uuid4())),
    ):
        await pool.execute(
            "INSERT INTO so_doanh_thu (clinic_id, visit_id, clinic_patient_id,"
            " nguon_loai, nguon_id, nhom, loai, so_tien, so_du_nguon, luc)"
            " SELECT clinic_id, visit_id, clinic_patient_id, $2, $3, $4, 'GHI_NHAN',"
            " 7000, 7000, now() FROM visit WHERE visit_id = $1::uuid",
            visit,
            loai,
            nguon,
            nhom,
        )
    co = {d.khoa: d for d in (await _kiem_khop(kw)).theo_dich_vu}
    assert co[f"KHAM:loai_kham:{ca.loai_kham}"].thuan >= 7000
    assert {"THUOC:khac:prescription", "VAT_TU:khac:vat_tu"} <= set(co)
    assert "DICH_VU:khac:phu_thu" in co

    # Ngày / khoá rác không 500; ô lạ → 422; lễ tân không có quyền.
    for rac in RAC:
        await cua.xem_bao_cao_tai_chinh(**{**kw, "tu": rac, "den": rac})
        await cua.xem_da_chot(**{**kw, "tu": rac, "den": rac})
        assert (await cua.xem_dong_cua_dich_vu(khoa=rac or "", **kw)).so_dong == 0
        with pytest.raises(ValidationError):
            await cua.xem_khach_nghia_vu(o=rac or "", moc="cuoi", **kw)
        with pytest.raises(ValidationError):
            await cua.xem_dong_cua_o_tien(
                o=rac or "", hinh_thuc=None, tai_khoan=None, **kw
            )
    le_tan: StaffIdentity = ca.le_tan
    with pytest.raises(SafetyGateError):
        await cua.xem_bao_cao_tai_chinh(**{**kw, "identity": le_tan})


def _gia(
    *,
    chet: bool = False,
    ben: str = "CLINIC",
    gia: list[int] | None = None,
    tien: dict[str, Any] | None = None,
    thieu: int = 0,
    luc_thu: int | None = None,
) -> tuple[bool, int | None]:
    bang = {"gia": [500] if gia is None else gia, "ben_thu": [ben]}
    don = {"id": "x", "visit_id": "v", "chet": chet}
    return gia_sau_giam(don, bang, tien, thieu, luc_thu)


def test_gia_sau_giam() -> None:
    assert _gia() == (True, 500)  # chưa thu: giá niêm yết
    da_thu = {"da_thu": True, "tien_thu": 400, "gia_cu": 500}
    assert _gia(tien=da_thu) == (True, 400)  # đã thu có giảm giá
    assert _gia(tien={**da_thu, "tien_thu": 100}, thieu=300) == (True, 400)  # trả thiếu
    assert _gia(chet=True, tien={**da_thu, "tien_thu": 0}, luc_thu=400) == (True, 400)
    assert _gia(ben="EXTERNAL_PARTNER") == (False, None)
    assert _gia(gia=[]) == (True, None)  # chưa có giá: đếm riêng, không coi là 0đ
    assert _gia(gia=[0]) == (True, 0)
