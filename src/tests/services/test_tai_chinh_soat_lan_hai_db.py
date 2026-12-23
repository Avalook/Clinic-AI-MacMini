"""Lỗi số tiền do người soát độc lập tìm ra ở lượt soát hai (23/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_tai_chinh_soat_lan_hai_db.py

Ba chuyện: việc đối tác làm trọn phải giữ giá như việc của phòng khám; bảng "Người
thu" cộng đúng ô tổng; phiếu trả trộn còn chờ chuyển khoản phải hiện ở mọi danh sách.
"""

# ruff: noqa: F811 — fixture pool được import từ bộ test đang có.

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, time, timedelta
from typing import Any

import asyncpg
import pytest

from clinicai.api.identity import ClinicRole
from clinicai.core.clock import CLINIC_TZ
from clinicai.services.bao_cao_cuoi_ngay_service import BaoCaoCuoiNgayService
from clinicai.services.cashier_board_service import CashierBoardService
from clinicai.services.danh_sach_hoa_don_service import DanhSachHoaDonService
from clinicai.services.doi_hinh_thuc_service import DoiHinhThucService
from clinicai.services.finance_gate import DUE, can_start
from clinicai.services.payment_service import PaymentService
from clinicai.services.quay_thu_service import QuayThuService
from clinicai.services.tai_chinh.doc.dong_tien import su_viec_tien
from clinicai.services.tai_chinh.doc.theo_thu_ngan import (
    nguoi_cua,
    nguoi_thu_cac_phieu,
)
from clinicai.services.xuat_hoa_don_service import XuatHoaDonService
from tests.services.test_check_in_lai_sau_hoan_tac_db import CLINIC, pool  # noqa: F401
from tests.services.test_tai_chinh_kb_dich_vu_db import _ca, _luot, _xac_minh
from tests.services.test_tai_chinh_sua_loi_2312_db import TRON, K, _doi_gia, _dt, _so
from tests.services.test_thu_mot_phan_db import _con_no, _tra
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca
from tests.services.test_tra_bang_vi_db import _luot_moi, _tra_vi, _vi_1080
from tests.services.test_xu_ly_no_db import _quan_ly
from tests.tai_chinh_kb import _gio

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def test_viec_doi_tac_lam_xong_giu_gia(pool: asyncpg.Pool) -> None:
    """Đường lấy mẫu đối tác chỉ ghi ``exec_status``: giá vẫn phải chụp lúc ấy."""
    ca, ma = await _ca(pool, xn=500)
    v, o, so = await _luot(pool, ca, ma, "doanh_thu")
    await pool.execute(
        "UPDATE service_order SET exec_status = 'performed', performed_by = $2::uuid,"
        " assigned_by = $2::uuid, assigned_at = now(), started_at = now(),"
        " finished_at = now(), room_id = (SELECT id FROM clinic_room"
        " WHERE clinic_id = $3::uuid AND is_active LIMIT 1) WHERE id = $1::uuid",
        o["xn"],
        ca.bac_si.staff_id,
        CLINIC,
    )
    chup = await pool.fetchval(
        "SELECT gia_luc_xong FROM service_order WHERE id = $1::uuid", o["xn"]
    )
    assert int(chup) == 500 * K
    await _doi_gia(pool, ma["xn"], 600 * K)
    assert await _con_no(pool, v) == 500 * K
    sd = await _so(pool, so.pid)
    assert (sd.khach_no, await _dt(pool, v)) in {(500 * K, 500 * K), (0, 0)}


# ── Phiếu trả trộn: mọi màn cùng một số ─────────────────────────────────────


def _ql(ca: Ca) -> Any:
    return replace(ca.thu_ngan, role=ClinicRole.MANAGEMENT)


async def _bao_cao(pool: asyncpg.Pool, ca: Ca) -> dict[str, Any]:
    bc = await BaoCaoCuoiNgayService(pool).bao_cao(identity=_ql(ca))
    return dict(bc["tai_chinh"] if "theo_nguoi_thu" not in bc else bc)


async def _nguoi_thu(pool: asyncpg.Pool, ca: Ca) -> dict[str, tuple[int, int]]:
    return {
        d["ten"]: (d["thu"], d["huy"])
        for d in (await _bao_cao(pool, ca))["theo_nguoi_thu"]
    }


async def _ten(pool: asyncpg.Pool, staff_id: str) -> str:
    return str(
        await pool.fetchval("SELECT full_name FROM staff WHERE id = $1::uuid", staff_id)
    )


async def _lich_su(
    pool: asyncpg.Pool, ca: Ca, visit: str, **them: Any
) -> tuple[tuple[int, int, int], list[tuple[str, int, int]]]:
    """((tổng gốc, hoàn/huỷ, còn lại), các dòng (loại, số tiền, chờ chuyển khoản))."""
    kq = await QuayThuService(pool).lich_su(identity=_ql(ca), tu=None, den=None, **them)
    (g,) = [k for k in kq["khach"] if k["visit_id"] == visit]
    dong = [(s["loai"], s["so_tien"], s.get("cho_ck") or 0) for s in g["su_kien"]]
    return (g["tong_goc"], g["tong_hoan"], g["con_lai"]), dong


async def _phieu(pool: asyncpg.Pool, ca: Ca, cid: str, **them: Any) -> dict[str, Any]:
    kq = await DanhSachHoaDonService(pool).xem(identity=_ql(ca), **them)
    return next(p for g in kq["khach"] for p in g["phieu"] if p["id"] == cid)


async def test_cho_chuyen_khoan_hien_du_o_moi_danh_sach(pool: asyncpg.Pool) -> None:
    ca, ma = await _ca(pool, a=1000)
    v, _o, _s = await _luot(pool, ca, ma, "dong_tien")
    ql = _ql(ca)
    hd0 = (await DanhSachHoaDonService(pool).xem(identity=ql))["tong"]["da_thu"]
    cid = await _tra(pool, ca, v, phan=TRON)

    so, dong = await _lich_su(pool, ca, v)
    assert so == (300 * K, 0, 300 * K)
    assert dong == [("thu", 300 * K, 700 * K)]

    p = await _phieu(pool, ca, cid)
    assert p["trang_thai"] == "CHO_CK"
    assert (p["so_tien"], p["da_thu"], p["cho_ck"]) == (1000 * K, 300 * K, 700 * K)
    assert (p["thu_rong"], p["thu_trong_ky"]) == (300 * K, False)
    assert p["nguoi_thu"] == await _ten(pool, ca.thu_ngan.staff_id)
    hd1 = await DanhSachHoaDonService(pool).xem(identity=ql)
    assert hd1["tong"]["da_thu"] - hd0 == 300 * K
    # Việc còn tồn: chỉ phần chuyển khoản chưa về, không phải cả phiếu.
    assert [
        x["so_tien"]
        for x in hd1["viec_ton"]
        if (x["loai"], x["visit_id"]) == ("CK_CHUA_VE", v)
    ] == [700 * K]
    tm = await _phieu(pool, ca, cid, hinh_thuc="CASH")
    ck = await _phieu(pool, ca, cid, hinh_thuc="TRANSFER")
    assert (tm["da_thu"], tm["thu_rong"], tm["cho_ck"]) == (300 * K, 300 * K, 0)
    assert (ck["da_thu"], ck["thu_rong"], ck["cho_ck"]) == (0, 0, 700 * K)
    # Tệp hoá đơn (MISA) chỉ xuất khi đã thu đủ.
    tep = (await XuatHoaDonService(pool).xem(identity=ql))["hoa_don"]
    assert cid not in {h["payment_cycle_id"] for h in tep}

    await _xac_minh(pool, ca, v, cid)
    so, dong = await _lich_su(pool, ca, v)
    assert (so, dong) == ((1000 * K, 0, 1000 * K), [("thu", 1000 * K, 0)])
    p = await _phieu(pool, ca, cid)
    assert (p["trang_thai"], p["da_thu"], p["cho_ck"]) == ("DA_THU", 1000 * K, 0)


async def test_huy_luc_cho_hien_ca_thu_lan_huy(pool: asyncpg.Pool) -> None:
    ca, ma = await _ca(pool, a=1000)
    v, _o, _s = await _luot(pool, ca, ma, "dong_tien")
    truoc = (await _bao_cao(pool, ca))["tong"]
    hd0 = (await DanhSachHoaDonService(pool).xem(identity=_ql(ca)))["tong"]
    cid = await _tra(pool, ca, v, phan=TRON)
    await PaymentService(pool).hoan_tac(
        payment_cycle_id=cid, ly_do="Khách chưa chuyển", identity=ca.thu_ngan
    )
    hd1 = (await DanhSachHoaDonService(pool).xem(identity=_ql(ca)))["tong"]
    assert hd1["so_huy"] - hd0["so_huy"] == 1
    assert hd1["gia_tri_huy"] - hd0["gia_tri_huy"] == 300 * K
    so, dong = await _lich_su(pool, ca, v)
    assert so == (300 * K, 300 * K, 0)
    assert dong == [("thu", 300 * K, 0), ("huy", -300 * K, 0)]
    p = await _phieu(pool, ca, cid)
    assert (p["trang_thai"], p["thu_rong"]) == ("CK_DA_HUY", 0)
    assert p["nguoi_thu"] == await _ten(pool, ca.thu_ngan.staff_id)
    assert [(e["loai"], e["so_tien"]) for e in p["su_kien"]] == [
        ("HUY_CHO_CK", -300 * K)
    ]
    bc = await _bao_cao(pool, ca)
    assert bc["tong"]["thuc_thu"] == truoc["thuc_thu"]
    (h,) = [x for x in bc["hoan_huy"] if x["id"] == cid]
    assert (h["loai"], h["so_tien"]) == ("huy", 300 * K)


async def test_huy_ngay_hom_sau_hien_o_ngay_huy(pool: asyncpg.Pool) -> None:
    """Tiền mặt nhận hôm qua, hôm nay huỷ: hôm qua +300k, hôm nay −300k ở lịch sử."""
    ca, ma = await _ca(pool, a=1000)
    v, _o, _s = await _luot(pool, ca, ma, "dong_tien")
    cid = await _tra(pool, ca, v, phan=TRON)
    await PaymentService(pool).hoan_tac(
        payment_cycle_id=cid, ly_do="Khách chưa chuyển", identity=ca.thu_ngan
    )
    async with pool.acquire() as c, c.transaction():
        await c.execute("SET LOCAL session_replication_role = replica")
        await c.execute(
            "UPDATE payment_cycle SET created_at = created_at - interval '1 day'"
            " WHERE payment_cycle_id = $1::uuid",
            cid,
        )
    nay = datetime.now(CLINIC_TZ).date()
    qua = nay - timedelta(days=1)

    async def so(ngay: Any) -> tuple[int, int, int]:
        kq = await QuayThuService(pool).lich_su(
            identity=_ql(ca), tu=ngay.isoformat(), den=ngay.isoformat()
        )
        (g,) = [k for k in kq["khach"] if k["visit_id"] == v]
        return g["tong_goc"], g["tong_hoan"], g["con_lai"]

    assert await so(qua) == (300 * K, 0, 300 * K)
    assert await so(nay) == (0, 300 * K, -300 * K)


# ── Bảng "Người thu" ────────────────────────────────────────────────────────


async def test_nguoi_thu_khop_o_tong_khi_nguoi_khac_xac_minh(
    pool: asyncpg.Pool,
) -> None:
    """Thu ngân cầm 300k tiền mặt, quản lý xác minh 700k: mỗi người đúng phần mình,
    tổng bảng bằng ô tổng, và mỗi thu ngân xem sổ mình chỉ thấy phần mình cầm."""
    ca, ma = await _ca(pool, a=1000)
    v, _o, _s = await _luot(pool, ca, ma, "dong_tien")
    a = await _ten(pool, ca.thu_ngan.staff_id)
    ql = await _quan_ly(pool, ca)
    b = await _ten(pool, ql.staff_id)
    dau = await _nguoi_thu(pool, ca)

    async def tang() -> tuple[int, int]:
        nay = await _nguoi_thu(pool, ca)
        x, y = (nay.get(n, (0, 0))[0] - dau.get(n, (0, 0))[0] for n in (a, b))
        return x, y

    cid = await _tra(pool, ca, v, phan=TRON)
    assert await tang() == (300 * K, 0)
    await _xac_minh(pool, replace(ca, thu_ngan=ql), v, cid)
    assert await tang() == (300 * K, 700 * K)
    bc = await _bao_cao(pool, ca)
    assert sum(d["thu"] for d in bc["theo_nguoi_thu"]) == bc["tong"]["thu"]

    dong_ho = datetime.now(CLINIC_TZ)
    khung = {
        "scope_starts": [dong_ho - timedelta(hours=1)],
        "scope_ends": [dong_ho + timedelta(hours=1)],
    }
    so, _d = await _lich_su(pool, ca, v, scope_actor=ca.thu_ngan.staff_id, **khung)
    assert so == (300 * K, 0, 300 * K)


@pytest.mark.parametrize(
    ("sang", "cua_thu_ngan", "cua_quan_ly"),
    # Đổi hết sang chuyển khoản: 300k rời sổ của thu ngân đã cầm nó. Đổi hết sang tiền
    # mặt: 700k khách trả thêm nằm ở tay người xác minh, không phải người lập phiếu.
    [("TRANSFER", 0, 0), ("CASH", 300 * K, 700 * K)],
)
async def test_doi_hinh_thuc_khong_tru_nham_nguoi(
    pool: asyncpg.Pool, sang: str, cua_thu_ngan: int, cua_quan_ly: int
) -> None:
    ca, ma = await _ca(pool, a=1000)
    v, _o, so = await _luot(pool, ca, ma, "dong_tien")
    ql = await _quan_ly(pool, ca)
    cid = await _tra(pool, ca, v, phan=TRON)
    await _xac_minh(pool, replace(ca, thu_ngan=ql), v, cid)
    await DoiHinhThucService(pool).doi(
        identity=ca.thu_ngan,
        payment_cycle_id=cid,
        hinh_thuc=sang,
        ly_do="Bấm nhầm hình thức",
    )
    async with pool.acquire() as c:
        ds = await su_viec_tien(
            c,
            tu=so.moc[0],
            den=await _gio(pool),
            clinic_id=CLINIC,
            clinic_patient_id=so.pid,
        )
        thu = await nguoi_thu_cac_phieu(c, CLINIC, ds)
    tien_mat = {ca.thu_ngan.staff_id: 0, ql.staff_id: 0}
    for s in ds:
        if s.hinh_thuc == "CASH":
            tien_mat[str(nguoi_cua(s, thu))] += s.so_tien
    assert tien_mat == {ca.thu_ngan.staff_id: cua_thu_ngan, ql.staff_id: cua_quan_ly}


async def test_chuyen_khoan_ve_hom_sau_dong_khop_o_tong(pool: asyncpg.Pool) -> None:
    """Tiền mặt nhận hôm qua, chuyển khoản về hôm nay: mỗi ngày một phần, dòng nào
    cũng bằng ô tổng của ngày ấy và nói rõ phần còn lại nằm ở nơi khác."""
    ca, ma = await _ca(pool, a=1000)
    v, _o, _s = await _luot(pool, ca, ma, "dong_tien")
    cid = await _tra(pool, ca, v, phan=TRON)
    await _xac_minh(pool, ca, v, cid)
    async with pool.acquire() as c, c.transaction():
        await c.execute("SET LOCAL session_replication_role = replica")
        await c.execute(
            "UPDATE payment_cycle SET created_at = created_at - interval '1 day'"
            " WHERE payment_cycle_id = $1::uuid",
            cid,
        )
    nay = datetime.now(CLINIC_TZ).date()
    # Người chỉ xem sổ của mình cũng phải thấy phần chuyển khoản mình xác minh hôm sau.
    for ngay, trong, ngoai, ai in (
        (nay - timedelta(days=1), 300 * K, 700 * K, None),
        (nay, 700 * K, 300 * K, None),
        (nay - timedelta(days=1), 300 * K, 700 * K, ca.thu_ngan.staff_id),
        (nay, 700 * K, 300 * K, ca.thu_ngan.staff_id),
    ):
        dau = datetime.combine(ngay, time.min, CLINIC_TZ)
        loc: dict[str, Any] = {
            "identity": _ql(ca),
            "tu": ngay.isoformat(),
            "den": ngay.isoformat(),
            "scope_starts": [dau],
            "scope_ends": [dau + timedelta(days=1)],
            "scope_actor": ai,
        }
        kq = await QuayThuService(pool).lich_su(**loc)
        gd = await CashierBoardService(pool).giao_dich(**loc)
        assert [
            (x["so_tien"], x["phan_ngoai_khung"])
            for x in gd["giao_dich"]
            if x["id"] == cid
        ] == [(1000 * K, ngoai)]
        if ai:  # người thu này chỉ có đúng một phiếu
            assert gd["thuc_thu"] == trong
        (g,) = [k for k in kq["khach"] if k["visit_id"] == v]
        (d,) = g["su_kien"]
        assert (g["tong_goc"], d["so_tien"], d["phan_ngoai_khung"]) == (
            trong,
            trong,
            ngoai,
        )
        for luc in (d["luc"], g["dau"], g["cuoi"]):
            assert datetime.fromisoformat(luc).astimezone(CLINIC_TZ).date() == ngay


async def test_phieu_tra_bang_vi_giu_so_tren_dong(pool: asyncpg.Pool) -> None:
    """Trả bằng ví không phải tiền thật: ô tổng 0, nhưng dòng vẫn ghi đủ số của phiếu
    và không nói tiền nằm ở ca khác."""
    ca, ma, _v1, so = await _vi_1080(pool, sb=600)
    v, _o = await _luot_moi(pool, ca, so.pid, ma["sb"])
    cid = await _tra_vi(pool, ca, v)
    kq = await QuayThuService(pool).lich_su(identity=_ql(ca), tu=None, den=None)
    (g,) = [k for k in kq["khach"] if k["visit_id"] == v]
    (d,) = g["su_kien"]
    assert (g["tong_goc"], d["so_tien"]) == (0, 600 * K)
    assert (g["hinh_thuc"], d["nhan_hinh_thuc"]) == (["VI"], "Ví")
    ban_in = await QuayThuService(pool).phieu(identity=_ql(ca), id_=cid)
    assert (ban_in["hinh_thuc"], ban_in["tong"]) == ("VI", 600 * K)
    assert "phan_ngoai_khung" not in d
    gd = await CashierBoardService(pool).giao_dich(identity=_ql(ca), tu=None, den=None)
    (x,) = [x for x in gd["giao_dich"] if x["id"] == cid]
    assert (x["so_tien"], x["phan_ngoai_khung"]) == (600 * K, None)


async def test_nguoi_khac_xac_minh_hom_sau_dong_0_dong_dung_ngay(
    pool: asyncpg.Pool,
) -> None:
    """Thu ngân lập chuyển khoản hôm qua, người khác xác minh hôm nay: sổ hôm qua của
    thu ngân hiện dòng 0 đồng, mang giờ lập phiếu chứ không phải giờ hôm nay."""
    ca, ma = await _ca(pool, a=1000)
    v, _o, _s = await _luot(pool, ca, ma, "dong_tien")
    cid = await _tra(pool, ca, v, method="TRANSFER")
    await _xac_minh(pool, replace(ca, thu_ngan=await _quan_ly(pool, ca)), v, cid)
    async with pool.acquire() as c, c.transaction():
        await c.execute("SET LOCAL session_replication_role = replica")
        await c.execute(
            "UPDATE payment_cycle SET created_at = created_at - interval '1 day'"
            " WHERE payment_cycle_id = $1::uuid",
            cid,
        )
    nay = datetime.now(CLINIC_TZ).date()
    for ngay in (nay - timedelta(days=1), nay):
        dau = datetime.combine(ngay, time.min, CLINIC_TZ)
        kq = await QuayThuService(pool).lich_su(
            identity=_ql(ca),
            tu=ngay.isoformat(),
            den=ngay.isoformat(),
            scope_starts=[dau],
            scope_ends=[dau + timedelta(days=1)],
            scope_actor=ca.thu_ngan.staff_id,
        )
        (g,) = [k for k in kq["khach"] if k["visit_id"] == v]
        (d,) = g["su_kien"]
        assert (d["so_tien"], d["phan_ngoai_khung"]) == (0, 1000 * K)
        for luc in (d["luc"], g["cuoi"]):
            assert datetime.fromisoformat(luc).astimezone(CLINIC_TZ).date() == ngay


async def test_cong_tai_chinh_theo_gia_luc_xong(pool: asyncpg.Pool) -> None:
    """Làm xong rồi tắt dòng giá: quầy vẫn đòi 500k thì cổng cũng phải nói còn nợ."""
    ca, ma = await _ca(pool, a=500)
    v, o, _s = await _luot(pool, ca, ma, "doanh_thu")
    await pool.execute(
        "UPDATE service_order SET exec_status = 'performed', performed_by = $2::uuid,"
        " assigned_by = $2::uuid, assigned_at = now(), started_at = now(),"
        " finished_at = now(), room_id = (SELECT id FROM clinic_room"
        " WHERE clinic_id = $3::uuid AND is_active LIMIT 1) WHERE id = $1::uuid",
        o["a"],
        ca.bac_si.staff_id,
        CLINIC,
    )
    await pool.execute(
        "UPDATE service_price SET active = false WHERE service_code = $1", ma["a"]
    )
    assert await _con_no(pool, v) == 500 * K
    async with pool.acquire() as c:
        kq = await can_start(c, CLINIC, o["a"])
    assert kq is not None and kq.finance_state == DUE
