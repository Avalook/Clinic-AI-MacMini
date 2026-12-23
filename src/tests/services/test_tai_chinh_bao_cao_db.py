"""Màn Báo cáo tài chính: số trên màn cộng khớp danh sách mở ra từ nó.

scripts/test-nhanh.sh src/tests/services/test_tai_chinh_bao_cao_db.py
"""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import asyncpg
import pytest
import pytest_asyncio

from clinicai.api.exceptions import ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.api.v1.routers import tai_chinh_bao_cao as cua
from clinicai.core.exceptions import SafetyGateError
from clinicai.services.doi_hinh_thuc_service import DoiHinhThucService
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.payment_service import PaymentService
from clinicai.services.quay_thu_service import QuayThuService
from clinicai.services.tai_chinh.doc.da_chot import gia_sau_giam
from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien
from clinicai.services.tai_chinh.doc.theo_thu_ngan import bang_thu_ngan
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    pool,
)
from tests.services.test_luot_kham_service_db import _nguoi
from tests.services.test_mo_phong_dong_tien_db import _lam_xong, _lan_thu, _thu
from tests.services.test_tai_chinh_kb_dich_vu_db import (
    _bo,
    _ca,
    _hoan_tac_xong,
    _luot,
)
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
        t = await _mo_o_tien(kw, o)
        assert abs(t.tong) == abs(so), o
    for h in bc.theo_hinh_thuc:
        t = await _mo_o_tien(kw, "thuc_thu", hinh_thuc=h.ma)
        assert t.tong == h.thuc_thu
    await _kiem_gia_goc(kw, bc)
    await _kiem_thu_ngan(kw, bc)
    return bc


async def _mo_o_tien(kw: dict[str, Any], o: str, **loc: str | None) -> cua.DanhSachTien:
    khong = dict.fromkeys(("hinh_thuc", "tai_khoan", "loai", "nguoi"))
    tham_so: dict[str, Any] = {**kw, **khong, **loc}
    return await cua.xem_dong_cua_o_tien(o=o, **tham_so)


async def _kiem_gia_goc(kw: dict[str, Any], bc: cua.BaoCaoTaiChinh) -> None:
    """Giá gốc − giảm giá − trả lại = thuần ở mọi nhóm; bấm ô nào ra đủ ô ấy."""
    assert bc.gia_goc.tong.thuan == bc.doanh_thu.tong.thuan
    for nhom, g in [("", bc.gia_goc.tong), *bc.gia_goc.theo_nhom.items()]:
        assert g.gia_goc - g.giam_gia - g.tra_lai == g.thuan, nhom
        for o, so in g.model_dump().items():
            ds = await cua.xem_dong_cua_o_doanh_thu(o=o, nhom=nhom, **kw)
            assert ds.tong == so, (nhom, o)


async def _kiem_thu_ngan(kw: dict[str, Any], bc: cua.BaoCaoTaiChinh) -> None:
    """Cộng các bảng = dòng tiền; cộng các dòng = dòng tổng; bấm ô nào ra đủ ô ấy."""
    chung = [b.tong[-1] for b in bc.theo_thu_ngan]
    assert sum(o.thuc_thu.so_tien for o in chung) == bc.dong_tien.thuc_thu
    for b in bc.theo_thu_ngan:
        for i, c in enumerate(b.cot):
            for khoi in ("thu", "ra", "thuc_thu"):
                cac = [getattr(d.o[i], khoi).so_tien for d in b.dong]
                assert sum(cac) == getattr(b.tong[i], khoi).so_tien
                for d, so in zip(b.dong, cac, strict=True):
                    t = await _mo_o_tien(
                        kw,
                        khoi,
                        hinh_thuc=c.hinh_thuc,
                        tai_khoan=c.tai_khoan,
                        loai=b.loai,
                        nguoi=d.nguoi_id or "",
                    )
                    assert abs(t.tong) == abs(so), (d.ten, c.ten, khoi)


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
            await _mo_o_tien(kw, rac or "")
        with pytest.raises(ValidationError):
            await cua.xem_dong_cua_o_doanh_thu(o=rac or "", nhom="", **kw)
        with pytest.raises(ValidationError):
            await cua.xem_dong_cua_o_doanh_thu(o="thuan", nhom=rac or "x", **kw)
        la = await _mo_o_tien(kw, "thu", nguoi=rac or "x", loai=rac or "x")
        assert la.so_dong == 0
    le_tan: StaffIdentity = ca.le_tan
    with pytest.raises(SafetyGateError):
        await cua.xem_bao_cao_tai_chinh(**{**kw, "identity": le_tan})


async def _thu_giam(pool: asyncpg.Pool, ca: Ca, visit: str, giam: int) -> None:  # noqa: F811
    await PaymentService(pool).record_payment(
        visit_id=visit,
        kind="dich_vu",
        amount=None,
        clinic_patient_id=None,
        identity=ca.thu_ngan,
        method="CASH",
        idempotency_key=uuid.uuid4().hex,
        discount_type="AMOUNT",
        discount_value=giam,
        discount_reason="Khách quen",
    )


@pytest.mark.db
@pytest.mark.asyncio
async def test_giam_gia_va_hai_thu_ngan(
    pool: asyncpg.Pool,  # noqa: F811
    lam_truoc: None,
) -> None:
    """Trả trước được giảm, làm trước được giảm, trả lại; hai người thu, người thứ ba
    hoàn và người thứ tư đổi hình thức."""
    ca, ma = await _ca(pool, a=500, b=300)
    kw = await _quan_ly(pool, ca)
    async with pool.acquire() as conn:
        hai = await _nguoi(conn, ca.loc, "CASHIER")
        ba = await _nguoi(conn, ca.loc, "CASHIER")
    truoc = (await _kiem_khop(kw)).gia_goc.tong

    # Lượt 1: trả trước, giảm 80k, rồi làm cả hai; sau đó hoàn tác "xong" của b.
    v1, d1, _ = await _luot(pool, ca, ma, "doanh_thu")
    await _thu_giam(pool, ca, v1, 80_000)
    await _lam_xong(pool, ca, d1["a"])
    await _lam_xong(pool, ca, d1["b"])
    # Lượt 2, người thu khác: làm a trước, lúc thu mới giảm 40k; b bỏ sau khi thu.
    v2, d2, _ = await _luot(pool, ca, ma, "doanh_thu")
    await _lam_xong(pool, ca, d2["a"])
    await chay_ben_nhan(pool, *BEN_NHAN)
    await _thu_giam(pool, dataclasses.replace(ca, thu_ngan=hai), v2, 40_000)
    await chay_ben_nhan(pool, *BEN_NHAN)
    g = (await _kiem_khop(kw)).gia_goc.tong
    # a (500k) lượt 2 chỉ chịu phần giảm chia cho nó: 40k × 500/800.
    assert g.gia_goc - truoc.gia_goc == 800_000 + 500_000
    assert g.giam_gia - truoc.giam_gia == 80_000 + 25_000
    assert g.tra_lai == truoc.tra_lai

    await _hoan_tac_xong(pool, ca, d1["b"])
    await _bo(pool, ca, d2["b"])
    await HoanTienService(pool).hoan_tien_thua(identity=ba, visit_id=v2)
    cid = await _lan_thu(pool, v1, "PAID")
    assert cid
    await DoiHinhThucService(pool).doi(
        identity=ba,
        payment_cycle_id=cid,
        hinh_thuc="TRANSFER",
        hinh_thuc_cu="CASH",
        reference="FT-DOI-TN",
        ly_do="Khách chuyển khoản, bấm nhầm",
    )
    await chay_ben_nhan(pool, *BEN_NHAN)
    bc = await _kiem_khop(kw)
    assert bc.gia_goc.tong.tra_lai - truoc.tra_lai == 270_000  # b sau giảm 30k

    bang = next(b for b in bc.theo_thu_ngan if b.loai == "dich_vu")
    dong = {d.nguoi_id: d.o[-1] for d in bang.dong}
    mot = dong[ca.thu_ngan.staff_id]
    assert (mot.thu.so_tien, mot.thu.so_luong) == (720_000, 1)
    # Người khác đổi hình thức hộ: tiền vẫn của người thu, chỉ sang cột khác.
    tien_mat = next(i for i, c in enumerate(bang.cot) if c.hinh_thuc == "CASH")
    o1 = next(d for d in bang.dong if d.nguoi_id == ca.thu_ngan.staff_id).o[tien_mat]
    assert (o1.thuc_thu.so_tien, o1.thuc_thu.so_luong) == (0, 0)
    assert (dong[hai.staff_id].thuc_thu.so_tien) == 760_000
    # Tiền hoàn tính cho người chi, không trừ vào người đã thu.
    assert dong[hai.staff_id].ra.so_tien == 0
    assert (dong[ba.staff_id].thu.so_tien, dong[ba.staff_id].ra.so_tien) == (0, 285_000)

    # Khoản nào cũng mở được phiếu: khoản hoàn có phiếu hoàn riêng + phiếu thu gốc.
    ql, phieu = kw["identity"], QuayThuService(pool).phieu
    for d in (await _mo_o_tien(kw, "thuc_thu")).dong:
        assert (d.phieu_hoan_id is not None) == (d.loai == "HOAN")
        assert (await phieu(identity=ql, id_=d.phieu_id))["id"] == d.phieu_id
        if d.phieu_hoan_id:
            hoan = await phieu(identity=ql, id_=d.phieu_hoan_id, loai="hoan")
            assert hoan["tong"] == -d.so_tien


def _viec(**k: Any) -> SuViecTien:
    goc: dict[str, Any] = {
        "loai": "THU",
        "luc": datetime(2026, 12, 22, tzinfo=UTC),
        "so_tien": 100,
        "hinh_thuc": "CASH",
        "tai_khoan_id": None,
        "payment_cycle_id": "p1",
        "refund_id": None,
        "visit_id": "v1",
        "kind": "dich_vu",
        "boi": "A",
    }
    return SuViecTien(**{**goc, **k})


def test_bang_thu_ngan_dem_khach_va_don() -> None:
    ck = {"hinh_thuc": "TRANSFER", "tai_khoan_id": "tk"}
    ds = [
        _viec(),
        _viec(so_tien=50, **ck),  # cùng phiếu, trả hai hình thức
        _viec(visit_id="v2", payment_cycle_id="p2"),  # khách ấy, lượt khác
        _viec(kind="thuoc", payment_cycle_id="t1"),
        _viec(kind="thuoc", payment_cycle_id="t2"),
        # dữ liệu cũ, không rõ người thu
        _viec(payment_cycle_id="p9", visit_id=None, boi=None),
    ]
    dv, thuoc = bang_thu_ngan(
        ds,
        nguoi_thu={"p1": "A", "p2": "A", "t1": "A", "t2": "A", "p9": None},
        khach_cua={"v1": "k", "v2": "k"},
        ten_nguoi={"A": "Thu ngân A"},
        vi_tri={"A": ["Quầy 1"]},
        ten_tai_khoan={"tk": "Ngân hàng 1"},
    )
    assert [c["ten"] for c in dv["cot"]] == ["Tiền mặt", "Ngân hàng 1", "Tổng"]
    a, khong_ro = dv["dong"]
    assert [(o["thu"]["so_tien"], o["thu"]["so_luong"]) for o in a["o"]] == [
        (200, 1),
        (50, 1),
        (250, 1),
    ]
    assert (khong_ro["nguoi_id"], khong_ro["o"][-1]["thu"]["so_luong"]) == (None, 1)
    assert dv["tong"][-1]["thu"] == {"so_tien": 350, "so_luong": 2}
    assert (thuoc["don_vi"], thuoc["tong"][-1]["thu"]["so_luong"]) == ("đơn", 2)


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
