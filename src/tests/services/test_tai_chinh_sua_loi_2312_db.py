"""Các lỗi số tiền tìm ra khi soát tài chính 23/12/2026 — phần dịch vụ, dòng tiền, tệp.

    scripts/test-nhanh.sh src/tests/services/test_tai_chinh_sua_loi_2312_db.py

Mỗi bài là một chuyện có thể xảy ra ở quầy; trước khi sửa, bài nào cũng ra số sai.
"""

# ruff: noqa: F811 — fixture pool được import từ bộ test đang có.

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import datetime
from typing import Any

import asyncpg
import pytest
import pytest_asyncio

from clinicai.api.exceptions import ConflictError
from clinicai.api.identity import ClinicRole
from clinicai.services.bao_cao_cuoi_ngay_service import BaoCaoCuoiNgayService
from clinicai.services.payment_service import PaymentService
from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien, su_viec_tien
from clinicai.services.tai_chinh.doc.theo_thu_ngan import (
    nguoi_cua,
    nguoi_thu_cac_phieu,
)
from clinicai.services.tai_chinh.ghi.han_hoan_tac import lan_thu_qua_ca
from clinicai.services.tai_chinh.ghi.xu_ly_no import xoa_no
from clinicai.services.xuat_hoa_don_service import XuatHoaDonService
from tests.services.test_check_in_lai_sau_hoan_tac_db import CLINIC, pool  # noqa: F401
from tests.services.test_mo_phong_dong_tien_db import _lam_xong
from tests.services.test_tai_chinh_kb_dich_vu_db import (  # noqa: F401
    _bo,
    _ca,
    _lam_truoc_thu_sau,
    _luot,
    _xac_minh,
)
from tests.services.test_thu_mot_phan_db import _con_no, _huy, _tra
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca
from tests.services.test_tra_bang_vi_db import _luot_moi, _tra_vi
from tests.services.test_xu_ly_no_db import _quan_ly
from tests.tai_chinh_kb import BEN_NHAN, _gio, chay_ben_nhan, lech_cac_khach, so_du

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000
TRON = [
    {"hinh_thuc": "CASH", "so_tien": 300 * K, "khach_dua": 300 * K},
    {"hinh_thuc": "TRANSFER", "so_tien": 700 * K},
]


async def _so(pool: asyncpg.Pool, pid: str) -> Any:
    await chay_ben_nhan(pool, *BEN_NHAN)
    async with pool.acquire() as c:
        return await so_du(
            c, luc=await _gio(pool), clinic_id=CLINIC, clinic_patient_id=pid
        )


async def _dt(pool: asyncpg.Pool, visit: str) -> int:
    return int(
        await pool.fetchval(
            "SELECT coalesce(sum(so_tien), 0) FROM so_doanh_thu"
            " WHERE visit_id = $1::uuid",
            visit,
        )
    )


async def _doi_gia(pool: asyncpg.Pool, ma: str, gia: int) -> None:
    await pool.execute(
        "UPDATE service_price SET unit_price = $2 WHERE service_code = $1", ma, gia
    )


# ── Sửa bảng giá không đổi khoản cũ ─────────────────────────────────────────


@pytest.mark.parametrize("moi", [600 * K, 400 * K])
async def test_doi_gia_khong_doi_viec_da_xong(pool: asyncpg.Pool, moi: int) -> None:
    """Làm xong 500k chưa thu, bảng giá đổi: quầy, sổ nợ, doanh thu vẫn 500k."""
    ca, ma = await _ca(pool, sa=500, x=100)
    v, o, so = await _luot(pool, ca, ma, "doanh_thu")
    await _lam_xong(pool, ca, o["sa"])
    await _so(pool, so.pid)
    await _doi_gia(pool, ma["sa"], moi)
    assert await _con_no(pool, v) == 600 * K
    await _lam_xong(pool, ca, o["x"])  # việc khác của lượt làm sổ tính lại
    sd = await _so(pool, so.pid)
    assert (sd.khach_no, await _dt(pool, v)) == (600 * K, 600 * K)
    await _tra(pool, ca, v)
    sd = await _so(pool, so.pid)
    assert (sd.khach_no, sd.vi, await _dt(pool, v)) == (0, 0, 600 * K)


async def test_chua_lam_thi_theo_bang_gia_moi(pool: asyncpg.Pool) -> None:
    ca, ma = await _ca(pool, sa=500)
    v, _o, _so_ = await _luot(pool, ca, ma, "doanh_thu")
    await _doi_gia(pool, ma["sa"], 600 * K)
    assert await _con_no(pool, v) == 600 * K


async def test_doi_gia_roi_huy_phieu_thu(pool: asyncpg.Pool) -> None:
    """Đã thu và làm xong 500k, giá lên 600k, huỷ phiếu: khách nợ 500k, không 600k."""
    ca, ma = await _ca(pool, sa=500)
    v, o, so = await _luot(pool, ca, ma, "doanh_thu")
    cid = await _tra(pool, ca, v)
    await _lam_xong(pool, ca, o["sa"])
    await _doi_gia(pool, ma["sa"], 600 * K)
    await _huy(pool, ca, v, cid)
    sd = await _so(pool, so.pid)
    assert (await _con_no(pool, v), sd.khach_no) == (500 * K, 500 * K)
    assert await _dt(pool, v) == 500 * K


# ── Lượt mở trước ngày bật sổ ───────────────────────────────────────────────


@pytest_asyncio.fixture
async def da_nap_dau_ky(pool: asyncpg.Pool) -> AsyncIterator[None]:
    """Như prod sau khi nạp xong số đầu kỳ; trả lại mốc cũ khi bài xong."""
    cu = await pool.fetchrow(
        "SELECT nap_xong, nap_hong FROM tai_chinh_moc WHERE clinic_id = $1::uuid",
        CLINIC,
    )
    assert cu is not None
    dat = (
        "UPDATE tai_chinh_moc SET nap_xong = $2, nap_hong = $3::jsonb"
        " WHERE clinic_id = $1::uuid"
    )
    await pool.execute(dat, CLINIC, True, "{}")
    yield
    await pool.execute(dat, CLINIC, cu["nap_xong"], cu["nap_hong"])


@pytest.mark.parametrize("da_thu", [True, False])
async def test_luot_mo_truoc_ngay_bat_so_lam_xong_sau(
    pool: asyncpg.Pool, da_nap_dau_ky: None, da_thu: bool
) -> None:
    """Lượt mở trước, làm xong SAU ngày bật sổ: là doanh thu thật, sổ cân."""
    ca, ma = await _ca(pool, sa=500)
    v, o, so = await _luot(pool, ca, ma, "doanh_thu")
    await pool.execute(
        "UPDATE visit SET created_at = '2000-01-01' WHERE visit_id = $1::uuid", v
    )
    if da_thu:
        await _tra(pool, ca, v)
        await _so(pool, so.pid)
    m = await _gio(pool)
    await _lam_xong(pool, ca, o["sa"])
    sd = await _so(pool, so.pid)
    assert await _dt(pool, v) == 500 * K
    assert sd.khach_no == (0 if da_thu else 500 * K)
    async with pool.acquire() as c:
        lech = await lech_cac_khach(c, CLINIC, tu=m, den=await _gio(pool))
    assert lech.get(so.pid, 0) == 0


# ── Trả trộn tiền mặt + chuyển khoản ────────────────────────────────────────


async def _viec(
    pool: asyncpg.Pool, pid: str, tu: datetime, den: datetime
) -> list[tuple[str, str | None, int]]:
    async with pool.acquire() as c:
        ds = await su_viec_tien(
            c, tu=tu, den=den, clinic_id=CLINIC, clinic_patient_id=pid
        )
    return sorted((s.loai, s.hinh_thuc, s.so_tien) for s in ds)


async def test_tra_tron_tien_mat_vao_ket_ngay(pool: asyncpg.Pool) -> None:
    """300k tiền mặt + 700k chuyển khoản: tiền mặt vào két tối nay, chuyển khoản vào
    lúc xác minh; sau xác minh số tối nay không đổi; sổ cân ở cả hai mốc."""
    ca, ma = await _ca(pool, a=1000)
    v, _o, so = await _luot(pool, ca, ma, "dong_tien")
    dau = so.moc[0]
    cid = await _tra(pool, ca, v, phan=TRON)
    m1 = await _gio(pool)
    assert await _viec(pool, so.pid, dau, m1) == [("THU", "CASH", 300 * K)]
    await _so(pool, so.pid)
    async with pool.acquire() as c:
        assert (await lech_cac_khach(c, CLINIC, tu=dau, den=m1)).get(so.pid, 0) == 0
    await _xac_minh(pool, ca, v, cid)
    m2 = await _gio(pool)
    assert await _viec(pool, so.pid, dau, m1) == [("THU", "CASH", 300 * K)]
    assert await _viec(pool, so.pid, m1, m2) == [("THU", "TRANSFER", 700 * K)]
    await _so(pool, so.pid)
    async with pool.acquire() as c:
        for a, b in ((dau, m1), (m1, m2), (dau, m2)):
            assert (await lech_cac_khach(c, CLINIC, tu=a, den=b)).get(so.pid, 0) == 0


async def test_tra_tron_huy_luc_cho_thi_tien_mat_ra(pool: asyncpg.Pool) -> None:
    ca, ma = await _ca(pool, a=1000)
    v, _o, so = await _luot(pool, ca, ma, "dong_tien")
    cid = await _tra(pool, ca, v, phan=TRON)
    m1 = await _gio(pool)
    # Hộp hỏi phải bảo trả lại đúng phần tiền mặt khách đã đưa.
    xem = await PaymentService(pool).xem_truoc_hoan_tac(
        payment_cycle_id=cid, identity=ca.thu_ngan
    )
    assert (xem["phai_tra"], xem["tra_vi"]) == (300 * K, False)
    await PaymentService(pool).hoan_tac(
        payment_cycle_id=cid, ly_do="Khách chưa chuyển", identity=ca.thu_ngan
    )
    m2 = await _gio(pool)
    assert await _viec(pool, so.pid, m1, m2) == [("HUY", "CASH", -300 * K)]
    tong = sum(x[2] for x in await _viec(pool, so.pid, so.moc[0], m2))
    assert tong == 0


async def test_tien_mat_tra_tron_cua_nguoi_lap_phieu(pool: asyncpg.Pool) -> None:
    """Quản lý xác minh hộ chuyển khoản: tiền mặt vẫn tính cho người đã cầm nó."""
    ca, ma = await _ca(pool, a=1000)
    v, _o, so = await _luot(pool, ca, ma, "dong_tien")
    cid = await _tra(pool, ca, v, phan=TRON)
    ql = await _quan_ly(pool, ca)
    await _xac_minh(pool, replace(ca, thu_ngan=ql), v, cid)
    async with pool.acquire() as c:
        ds: list[SuViecTien] = await su_viec_tien(
            c,
            tu=so.moc[0],
            den=await _gio(pool),
            clinic_id=CLINIC,
            clinic_patient_id=so.pid,
        )
        thu = await nguoi_thu_cac_phieu(c, CLINIC, ds)
    assert {s.hinh_thuc: nguoi_cua(s, thu) for s in ds} == {
        "CASH": ca.thu_ngan.staff_id,
        "TRANSFER": ql.staff_id,
    }


async def _cuoi_ngay(pool: asyncpg.Pool, ca: Ca) -> tuple[int, int, bool]:
    """(tiền mặt, chuyển khoản đã thu, hai cách cộng có khớp) của báo cáo cuối ngày."""
    ql = replace(ca.thu_ngan, role=ClinicRole.MANAGEMENT)
    dt = (await BaoCaoCuoiNgayService(pool).bao_cao(identity=ql))["tai_chinh"][
        "dong_tien"
    ]
    thu = dt["tien_thu"]
    return thu["tien_mat"], thu["chuyen_khoan"], dt["khop"]


async def test_bao_cao_cuoi_ngay_co_tien_mat_tra_tron(pool: asyncpg.Pool) -> None:
    ca, ma = await _ca(pool, a=1000)
    v, _o, _so_ = await _luot(pool, ca, ma, "dong_tien")
    tm0, ck0, khop0 = await _cuoi_ngay(pool, ca)
    cid = await _tra(pool, ca, v, phan=TRON)
    assert await _cuoi_ngay(pool, ca) == (tm0 + 300 * K, ck0, khop0)
    await _xac_minh(pool, ca, v, cid)
    assert await _cuoi_ngay(pool, ca) == (tm0 + 300 * K, ck0 + 700 * K, khop0)


# ── Xoá nợ từng món ─────────────────────────────────────────────────────────


async def test_xoa_no_khong_che_mon_lam_sau(pool: asyncpg.Pool) -> None:
    """Xoá nợ món x (500k), làm thêm món y (300k), hoàn tác xong món x: y vẫn nợ
    300k ở cả quầy lẫn sổ — phần xoá của x không bù sang y."""
    from tests.services.test_tai_chinh_kb_dich_vu_db import _hoan_tac_xong

    ca, ma = await _ca(pool, x=500, y=300)
    v, o, so = await _luot(pool, ca, ma, "nghia_vu")
    await _lam_xong(pool, ca, o["x"])
    await chay_ben_nhan(pool, *BEN_NHAN)
    await xoa_no(pool, await _quan_ly(pool, ca), visit_id=v, ly_do="Khách khó khăn")
    await _lam_xong(pool, ca, o["y"])
    sd = await _so(pool, so.pid)
    assert (sd.khach_no, sd.no_da_xoa) == (300 * K, 500 * K)
    await _hoan_tac_xong(pool, ca, o["x"])
    sd = await _so(pool, so.pid)
    assert (sd.khach_no, sd.no_da_xoa) == (300 * K, 0)


# ── Hoàn tác phiếu thu chỉ trong ngày ───────────────────────────────────────


async def test_qua_ngay_khong_hoan_tac_duoc(pool: asyncpg.Pool) -> None:
    """Không ai chốt ca: phiếu hôm qua vẫn không hoàn tác được, phiếu hôm nay được."""
    ca, ma = await _ca(pool, a=500)
    v, _o, _so_ = await _luot(pool, ca, ma, "dong_tien")
    cid = await _tra(pool, ca, v)
    async with pool.acquire() as c:
        assert await lan_thu_qua_ca(c, CLINIC, [cid]) == set()
    async with pool.acquire() as c, c.transaction():
        await c.execute("SET LOCAL session_replication_role = replica")
        await c.execute(
            "UPDATE payment_cycle SET paid_at = paid_at - interval '1 day'"
            " WHERE payment_cycle_id = $1::uuid",
            cid,
        )
    with pytest.raises(ConflictError, match="qua ngày"):
        await PaymentService(pool).hoan_tac(
            payment_cycle_id=cid, ly_do="Thu nhầm", identity=ca.thu_ngan
        )
    assert (
        await pool.fetchval(
            "SELECT status FROM payment_cycle WHERE payment_cycle_id = $1::uuid", cid
        )
        == "PAID"
    )


# ── Tệp hoá đơn: một khoản tiền một lần ─────────────────────────────────────


async def _tep(pool: asyncpg.Pool, ca: Ca, visits: list[str]) -> dict[str, int]:
    """Lượt → tổng tiền các phiếu của lượt trên tệp hoá đơn."""
    cua = {
        str(r["id"]): str(r["v"])
        for r in await pool.fetch(
            "SELECT payment_cycle_id AS id, visit_id AS v FROM payment_cycle"
            " WHERE visit_id = ANY($1::uuid[])",
            visits,
        )
    }
    ql = replace(ca.thu_ngan, role=ClinicRole.MANAGEMENT)
    ra = dict.fromkeys(visits, 0)
    for h in (await XuatHoaDonService(pool).xem(identity=ql))["hoa_don"]:
        if h["payment_cycle_id"] in cua:
            ra[cua[h["payment_cycle_id"]]] += h["tong"]
    return ra


async def test_tep_hoa_don_vi_tu_mon_bo_khong_len_hai_lan(pool: asyncpg.Pool) -> None:
    """Trả 500k rồi bỏ món, dùng ví trả 300k ở lượt sau: khách đưa 500k thì tệp 500k."""
    ca, ma = await _ca(pool, a=500, b=300)
    v1, o, so = await _luot(pool, ca, {"a": ma["a"]}, "dong_tien")
    await _tra(pool, ca, v1)
    await _bo(pool, ca, o["a"])
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["b"])
    cid = await _tra_vi(pool, ca, v2)
    assert await _tep(pool, ca, [v1, v2]) == {v1: 500 * K, v2: 0}
    # Hoàn tác phiếu Ví: tiền tự về ví, hộp hỏi không bảo trả tiền mặt.
    xem = await PaymentService(pool).xem_truoc_hoan_tac(
        payment_cycle_id=cid, identity=ca.thu_ngan
    )
    assert (xem["phai_tra"], xem["tra_vi"]) == (0, True)


async def test_tep_hoa_don_tien_gui_truoc_len_khi_dung(pool: asyncpg.Pool) -> None:
    """Trả 700k cho món 500k (gửi ví 200k), dùng ví trả 200k ở lượt sau: 200k ấy lên
    hoá đơn đúng lúc dùng — cả tệp bằng 700k khách đã đưa."""
    ca, ma = await _ca(pool, a=500, b=200)
    v1, _o, so = await _luot(pool, ca, {"a": ma["a"]}, "dong_tien")
    await _tra(pool, ca, v1, 700)
    assert await _tep(pool, ca, [v1]) == {v1: 500 * K}
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["b"])
    await _tra_vi(pool, ca, v2)
    assert await _tep(pool, ca, [v1, v2]) == {v1: 500 * K, v2: 200 * K}
