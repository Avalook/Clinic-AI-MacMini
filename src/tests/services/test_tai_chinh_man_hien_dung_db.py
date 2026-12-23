"""Màn tài chính hiện đúng số trong các ca dễ lệch (soát trước PR 22–23/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_tai_chinh_man_hien_dung_db.py

Mỗi bài dựng lại một lỗi thật tìm thấy lúc soát: trả bằng ví bị tính là tiền mới,
khách đang ngồi ở phòng khám bị tính là nợ, hai lượt cùng hiện một số ví, bấm nhầm
rồi làm lại thành bán hai lần, quầy mất nút "Khách không làm".
"""

# ruff: noqa: F811 — fixture pool được import từ bộ test đang có.

from __future__ import annotations

from datetime import timedelta
from typing import Any

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.core.clock import now_vn
from clinicai.events.catalogue import SO_NGHIA_VU
from clinicai.services.bao_cao_cuoi_ngay_service import BaoCaoCuoiNgayService
from clinicai.services.cashier_board_service import CashierBoardService
from clinicai.services.danh_sach_hoa_don_service import DanhSachHoaDonService
from clinicai.services.payment_service import PaymentService
from clinicai.services.tai_chinh.doc.gia_goc import DONG_GIA_GOC_SQL
from clinicai.services.tai_chinh.doc.nghia_vu import no_luot_tai
from clinicai.services.tai_chinh.doc.no_va_vi import no_va_vi
from clinicai.services.tai_chinh.ghi.xu_ly_no import hoan_vi
from tests.chay_nguoi_dua_tin import chay_ben_nhan
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_mo_phong_dong_tien_db import _lam_xong, _lan_thu, _thu
from tests.services.test_nhan_tai_phong_db import _dat_day, _tra_day
from tests.services.test_tai_chinh_bao_cao_db import (  # noqa: F401
    _thu_giam,
    lam_truoc,
)
from tests.services.test_tai_chinh_kb_dich_vu_db import (
    _bo,
    _ca,
    _hoan_tac_xong,
    _luot,
    _xong_lai,
)
from tests.services.test_thu_tien_xep_phong_mang_sang_db import _lui_ngay
from tests.services.test_tra_bang_vi_db import _luot_moi, _tra_vi, _vi, _vi_1080
from tests.services.test_xu_ly_no_db import _quan_ly
from tests.tai_chinh_kb import BEN_NHAN

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000


async def test_tra_bang_vi_khong_phai_tien_moi(pool: asyncpg.Pool) -> None:
    """Trả 600k bằng ví: phiếu hiện ở /hoa-don với hình thức "Ví", đã thu 0đ; dòng của
    thu ngân này ở báo cáo cuối ngày không đổi (chỉ so dòng của ca này: bài khác cùng
    DB cũng đang thu tiền)."""
    ca, ma, _v1, so = await _vi_1080(pool, sb=600)
    ql = await _quan_ly(pool, ca)
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["sb"])
    bao_cao = BaoCaoCuoiNgayService(pool).bao_cao

    def cac_so(bc: dict[str, Any]) -> tuple[int, int]:
        [n] = [n for n in bc["theo_nguoi_thu"] if n["ten"] == ca.thu_ngan.full_name]
        return int(n["thu"]), int(n["so_phieu"])

    truoc = cac_so(await bao_cao(identity=ql))
    assert truoc == (1080 * K, 1)
    cid = await _tra_vi(pool, ca, v2)
    assert cac_so(await bao_cao(identity=ql)) == truoc

    ngay = now_vn().date().isoformat()
    ma_bn = await pool.fetchval(
        "SELECT patient_code FROM patient WHERE clinic_patient_id = $1::uuid", so.pid
    )
    ds = await DanhSachHoaDonService(pool).xem(
        identity=ql, tu=ngay, den=ngay, tim=str(ma_bn)
    )
    [khach] = ds["khach"]
    phieu = {p["id"]: p for p in khach["phieu"]}
    p = phieu[cid]
    assert (p["so_tien"], p["da_thu"], p["thu_rong"]) == (600 * K, 0, 0)
    assert p["nhan_hinh_thuc"] == "Ví"
    assert khach["da_thu"] == 1080 * K  # chỉ lần trả tiền mặt đầu


async def test_khach_dang_ngoi_chua_la_no(pool: asyncpg.Pool, lam_truoc: None) -> None:
    """Làm xong chưa trả, khách còn ở phòng khám: "khách còn nợ cuối ngày" của HÔM NAY
    (mốc nửa đêm sắp tới) chưa tính. Sang ngày sau mà chưa trả thì tính."""
    ca, ma = await _ca(pool, a=500)
    v, o, _ = await _luot(pool, ca, ma, "nghia_vu")
    await _lam_xong(pool, ca, o["a"])
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    nua_dem = now_vn().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(
        days=1
    )
    async with pool.acquire() as conn:
        assert v not in await no_luot_tai(conn, CLINIC, nua_dem)
        await _lui_ngay(pool, v)
        assert (await no_luot_tai(conn, CLINIC, nua_dem))[v] == 500 * K


async def test_vi_chia_ve_tung_luot_cong_dung_vi_khach(pool: asyncpg.Pool) -> None:
    """Lượt 1 dư 300k, lượt 2 dư 200k, lượt 3 trả bằng ví 250k → ví 250k. Tiêu tiền cũ
    trước: lượt 1 còn 50k, lượt 2 còn 200k (trước đây hiện 250k + 200k)."""
    ca, ma = await _ca(pool, a=300, b=200, c=250)
    v1, o1, so = await _luot(pool, ca, {"a": ma["a"]}, "nghia_vu")
    await _thu(pool, ca, v1)
    await _bo(pool, ca, o1["a"])
    v2, b = await _luot_moi(pool, ca, so.pid, ma["b"])
    await _thu(pool, ca, v2)
    await _bo(pool, ca, b)
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    v3, _ = await _luot_moi(pool, ca, so.pid, ma["c"])
    await _tra_vi(pool, ca, v3)
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    ql = await _quan_ly(pool, ca)
    dong = [d for d in (await no_va_vi(pool, ql))["vi"] if d["khach_id"] == so.pid]
    assert {d["visit_id"]: d["con_lai"] for d in dong} == {v1: 50 * K, v2: 200 * K}
    assert sum(d["con_lai"] for d in dong) == await _vi(pool, so.pid) == 250 * K


async def test_hoan_vi_bam_hai_lan_chi_hoan_mot(pool: asyncpg.Pool) -> None:
    """Hai người cùng mở màn thấy 1.080k, cùng hoàn 100k: người sau nhận 409, tải lại
    thấy số mới rồi mới hoàn tiếp được."""
    ca, _ma, v1, so = await _vi_1080(pool)
    ql = await _quan_ly(pool, ca)
    await chay_ben_nhan(pool, SO_NGHIA_VU)

    async def dang_thua() -> int:
        ds = (await no_va_vi(pool, ql))["vi"]
        return next(int(d["dang_thua"]) for d in ds if d["khach_id"] == so.pid)

    kw: dict[str, Any] = {
        "visit_id": v1,
        "ly_do": "Khách xin lại tiền",
        "method": "CASH",
        "so_tien": 100 * K,
    }
    thay = await dang_thua()
    assert thay == 1080 * K
    await hoan_vi(pool, ql, da_thay=thay, **kw)
    with pytest.raises(ConflictError, match="vừa thay đổi"):
        await hoan_vi(pool, ql, da_thay=thay, **kw)
    assert await _vi(pool, so.pid) == 980 * K
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    await hoan_vi(pool, ql, da_thay=await dang_thua(), **kw)
    assert await _vi(pool, so.pid) == 880 * K


async def test_bam_nham_roi_lam_lai_khong_thanh_ban_hai_lan(
    pool: asyncpg.Pool, lam_truoc: None
) -> None:
    """Một dịch vụ 500k. Bấm xong nhầm → làm lại; thu có giảm 80k → hoàn tác lần thu.
    Báo cáo: giá gốc 500k, giảm 0, trả lại 0 — không phải bán 1.000k trả lại 500k."""
    ca, ma = await _ca(pool, a=500)
    v, o, _ = await _luot(pool, ca, ma, "doanh_thu")
    await _lam_xong(pool, ca, o["a"])
    await chay_ben_nhan(pool, *BEN_NHAN)
    await _hoan_tac_xong(pool, ca, o["a"])
    await chay_ben_nhan(pool, *BEN_NHAN)
    await _xong_lai(pool, ca, o["a"])
    await chay_ben_nhan(pool, *BEN_NHAN)

    async def doi() -> tuple[int, int, int]:
        # Đúng câu SQL của báo cáo, chỉ lấy dòng của lượt này.
        nay = now_vn()
        r = await pool.fetchrow(
            "SELECT sum(gia_goc)::int AS a, sum(giam_gia)::int AS b,"
            f" sum(tra_lai)::int AS c FROM ({DONG_GIA_GOC_SQL}) y"
            " WHERE visit_id::text = $4",
            CLINIC,
            nay - timedelta(days=1),
            nay + timedelta(days=1),
            v,
        )
        return r["a"], r["b"], r["c"]

    assert await doi() == (500 * K, 0, 0)
    await _thu_giam(pool, ca, v, 80 * K)
    await chay_ben_nhan(pool, *BEN_NHAN)
    assert await doi() == (500 * K, 80 * K, 0)
    cid = await _lan_thu(pool, v, "PAID")
    assert cid
    await PaymentService(pool).hoan_tac(
        payment_cycle_id=cid, ly_do="Bấm nhầm", identity=ca.thu_ngan
    )
    await chay_ben_nhan(pool, *BEN_NHAN)
    assert await doi() == (500 * K, 0, 0)


@pytest.mark.parametrize("nhan_tai_phong", [False, True])
async def test_quay_luon_con_nut_khach_khong_lam(
    pool: asyncpg.Pool, nhan_tai_phong: bool
) -> None:
    """Phòng bật "Nhận tại phòng" (prod đang bật): ô xếp phòng trống, nhưng quầy vẫn
    biết lượt còn dịch vụ đã trả chưa làm. Bỏ rồi, hoặc khách về rồi, thì hết cờ."""
    ca, ma = await _ca(pool, a=500, b=300)
    v, o, _ = await _luot(pool, ca, ma, "nghia_vu")
    svc = CashierBoardService(pool)

    async def co() -> bool:
        b = await svc.board(identity=ca.thu_ngan, modes=["dich_vu"])
        return any(i["con_dv_da_tra"] for i in b["items"] if i["visit_id"] == v)

    cu = await _dat_day(pool, "nhan_tai_phong", nhan_tai_phong)
    try:
        assert not await co()  # chưa trả đồng nào
        await _thu(pool, ca, v)
        assert await co()
        await _bo(pool, ca, o["a"])
        assert await co()  # còn b
        await pool.execute(
            "UPDATE visit SET closed_at = now() WHERE visit_id = $1::uuid", v
        )
        assert not await co()  # khách đã về: việc này nằm ở Việc tồn
    finally:
        await _tra_day(pool, "nhan_tai_phong", cu)
