"""Khách trả thiếu / trả dư một hoá đơn dịch vụ (tài liệu nghiệp vụ AC03, AC04).

    scripts/test-nhanh.sh src/tests/services/test_thu_mot_phan_db.py

Kịch bản của tài liệu: dịch vụ 2.000.000, khách trả 1.500.000 rồi trả nốt 500.000 —
doanh thu vẫn 2.000.000 đúng một lần, lần trả nốt chỉ là tiền vào. Chạy ba lớp bằng
khung KB. Bất biến "một dòng còn thiếu chỉ trả nốt một lần" và "không huỷ lần trước
khi còn lần trả nốt" ép ở Postgres (migration 20261222160000).
"""

from __future__ import annotations

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError, ValidationError
from clinicai.services.bill_service import hoa_don_con_no_lo
from clinicai.services.cong_no_service import CongNoService
from clinicai.services.payment_service import PaymentService
from clinicai.services.tai_chinh.ghi.xu_ly_no import hoan_vi, khoi_phuc_no, xoa_no
from clinicai.services.tai_chinh.vi import vi_kha_dung
from clinicai.services.tien_thua_service import tien_thua_khi_ve
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_mo_phong_dong_tien_db import _lam_xong, _ve
from tests.services.test_tai_chinh_kb_dich_vu_db import (  # noqa: F401
    _bo,
    _ca,
    _chi_dinh,
    _lam_truoc_thu_sau,
    _luot,
    _xac_minh,
)
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca, _khoa
from tests.services.test_xu_ly_no_db import _quan_ly
from tests.tai_chinh_kb import THEO_LOP, Ngay

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000


async def _tra(
    pool: asyncpg.Pool,  # noqa: F811
    ca: Ca,
    visit: str,
    nghin: int | None = None,
    method: str = "CASH",
    **them: object,
) -> str:
    """Thu dịch vụ của lượt; ``nghin`` = khách trả lần này (None = đủ hoá đơn)."""
    kq = await PaymentService(pool).record_payment(
        visit_id=visit,
        kind="dich_vu",
        amount=None,
        clinic_patient_id=None,
        identity=ca.thu_ngan,
        method=method,
        idempotency_key=_khoa(),
        thuc_thu=None if nghin is None else nghin * K,
        **them,  # type: ignore[arg-type]
    )
    return str(kq["payment_cycle_id"])


async def _con_no(pool: asyncpg.Pool, visit: str) -> int:  # noqa: F811
    async with pool.acquire() as conn:
        hd = await hoa_don_con_no_lo(conn, clinic_id=CLINIC, visit_ids=[visit])
    return int(hd[visit].tong)


async def _huy(pool: asyncpg.Pool, ca: Ca, visit: str, cid: str) -> None:  # noqa: F811
    await PaymentService(pool).void_payment(
        payment_cycle_id=cid,
        visit_id=visit,
        kind="dich_vu",
        reason="Bấm nhầm số tiền",
        identity=ca.thu_ngan,
    )


@THEO_LOP
async def test_tra_thieu_roi_tra_not(pool: asyncpg.Pool, lop: str) -> None:  # noqa: F811
    """Ngày 1 làm xong 2.000k, trả 1.500k → nợ 500k. Ngày 2 trả nốt: hết nợ, doanh
    thu không tăng thêm."""
    ca, ma = await _ca(pool, a=2000)
    v, o, so = await _luot(pool, ca, ma, lop)
    await _tra(pool, ca, v, 1500)
    assert await _con_no(pool, v) == 500 * K
    await _lam_xong(pool, ca, o["a"])
    await so.het_ngay(Ngay(tien=1500, dt=2000, no=500))
    await _tra(pool, ca, v)
    assert await _con_no(pool, v) == 0
    await so.het_ngay(Ngay(tien=500, dt=0, no=0))
    await so.ket_thuc()


@THEO_LOP
async def test_tra_thieu_ba_lan(pool: asyncpg.Pool, lop: str) -> None:  # noqa: F811
    """Trả làm ba lần: phần thiếu nối tiếp, tổng tiền vào đúng giá dịch vụ."""
    ca, ma = await _ca(pool, a=900)
    v, o, so = await _luot(pool, ca, ma, lop)
    await _tra(pool, ca, v, 300)
    await _tra(pool, ca, v, 400)
    assert await _con_no(pool, v) == 200 * K
    await _lam_xong(pool, ca, o["a"])
    await _tra(pool, ca, v)
    assert await _con_no(pool, v) == 0
    await so.het_ngay(Ngay(tien=900, dt=900))
    await so.ket_thuc()


@THEO_LOP
async def test_tra_du_vao_vi(pool: asyncpg.Pool, lop: str) -> None:  # noqa: F811
    """Hoá đơn 800k, khách đưa 1.000k và để lại: doanh thu 800k, ví 200k."""
    ca, ma = await _ca(pool, a=800)
    v, o, so = await _luot(pool, ca, ma, lop)
    await _tra(pool, ca, v, 1000)
    await _lam_xong(pool, ca, o["a"])
    await so.het_ngay(Ngay(tien=1000, dt=800, vi=200))
    async with pool.acquire() as conn:
        assert await vi_kha_dung(conn, CLINIC, so.pid) == 200 * K
        thua = await tien_thua_khi_ve(conn, CLINIC, v)
    assert int(thua["tong"]) == 200 * K
    assert [d["loai"] for d in thua["dong"]] == ["GUI_VI"]
    await so.ket_thuc()


@THEO_LOP
async def test_tra_thieu_roi_bo_dich_vu(pool: asyncpg.Pool, lop: str) -> None:  # noqa: F811
    """Trả 1.500k / 2.000k rồi không làm: hết nợ, ví đúng 1.500k ĐÃ TRẢ; hoàn đủ."""
    ca, ma = await _ca(pool, a=2000)
    v, o, so = await _luot(pool, ca, ma, lop)
    await _tra(pool, ca, v, 1500)
    await _bo(pool, ca, o["a"])
    assert await _con_no(pool, v) == 0
    await so.het_ngay(Ngay(tien=1500, vi=1500))
    ql = await _quan_ly(pool, ca)
    kq = await hoan_vi(pool, ql, visit_id=v, ly_do="Khách xin lại", method="CASH")
    assert kq["so_tien"] == 1500 * K
    await so.het_ngay(Ngay(tien=-1500))
    await so.ket_thuc()


@THEO_LOP
async def test_tra_not_roi_bo_dich_vu(pool: asyncpg.Pool, lop: str) -> None:  # noqa: F811
    """Trả hai lần đủ 2.000k rồi không làm: cả hai lần vào ví, hoàn đủ 2.000k."""
    ca, ma = await _ca(pool, a=2000)
    v, o, so = await _luot(pool, ca, ma, lop)
    await _tra(pool, ca, v, 1500)
    await _tra(pool, ca, v)
    await _bo(pool, ca, o["a"])
    await so.het_ngay(Ngay(tien=2000, vi=2000))
    ql = await _quan_ly(pool, ca)
    kq = await hoan_vi(pool, ql, visit_id=v, ly_do="Khách xin lại", method="CASH")
    assert kq["so_tien"] == 2000 * K
    await so.het_ngay(Ngay(tien=-2000))
    await so.ket_thuc()


@THEO_LOP
async def test_hoan_lai_tien_gui_vi(pool: asyncpg.Pool, lop: str) -> None:  # noqa: F811
    """Tiền dư gửi ví lấy lại được bằng [Hoàn ví]; doanh thu không đổi."""
    ca, ma = await _ca(pool, a=800)
    v, o, so = await _luot(pool, ca, ma, lop)
    await _tra(pool, ca, v, 1000)
    await _lam_xong(pool, ca, o["a"])
    await so.het_ngay(Ngay(tien=1000, dt=800, vi=200))
    ql = await _quan_ly(pool, ca)
    kq = await hoan_vi(pool, ql, visit_id=v, ly_do="Khách xin lại", method="CASH")
    assert kq["so_tien"] == 200 * K
    await so.het_ngay(Ngay(tien=-200))
    await so.ket_thuc()


async def test_huy_lan_truoc_khi_con_lan_tra_not(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Phải hoàn tác lần sau trước; hoàn tác xong thì nợ quay lại đúng số."""
    ca, ma = await _ca(pool, a=2000)
    v, _o, _so = await _luot(pool, ca, ma, "nghia_vu")
    l1 = await _tra(pool, ca, v, 1500)
    l2 = await _tra(pool, ca, v)
    with pytest.raises(ConflictError, match="lần thu sau"):
        await _huy(pool, ca, v, l1)
    await _huy(pool, ca, v, l2)
    assert await _con_no(pool, v) == 500 * K
    await _huy(pool, ca, v, l1)
    assert await _con_no(pool, v) == 2000 * K


async def test_chuyen_khoan_tra_thieu_roi_xac_minh(pool: asyncpg.Pool) -> None:  # noqa: F811
    """CK một phần chờ xác minh: phần thiếu vẫn hiện để thu, xác minh không báo lệch."""
    ca, ma = await _ca(pool, a=2000)
    v, _o, _so = await _luot(pool, ca, ma, "nghia_vu")
    l1 = await _tra(pool, ca, v, 1500, "TRANSFER")
    await _xac_minh(pool, ca, v, l1)
    assert await _con_no(pool, v) == 500 * K
    l2 = await _tra(pool, ca, v, None, "TRANSFER")
    await _xac_minh(pool, ca, v, l2)
    assert await _con_no(pool, v) == 0
    assert (
        await pool.fetchval(
            "SELECT sum(amount)::int FROM payment_cycle WHERE visit_id = $1::uuid"
            " AND status = 'PAID'",
            v,
        )
        == 2000 * K
    )


async def test_da_xoa_phan_thieu_thi_khoi_phuc_truoc_khi_huy_phieu(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    """Trả 1.500k / 2.000k, quản lý xoá 500k còn thiếu, thu ngân huỷ phiếu rồi thu lại:
    500k bị trừ hai lần, doanh thu hụt (bài bấm ngẫu nhiên hạt 80). Phải khôi phục nợ
    trước; khôi phục rồi thì huỷ được và quầy đòi lại đủ 2.000k."""
    ca, ma = await _ca(pool, a=2000)
    v, o, _so = await _luot(pool, ca, ma, "nghia_vu")
    ql = await _quan_ly(pool, ca)
    l1 = await _tra(pool, ca, v, 1500)
    await _lam_xong(pool, ca, o["a"])
    x = await xoa_no(pool, ql, visit_id=v, ly_do="Gọi ba lần không nghe")
    assert x["so_tien"] == 500 * K
    with pytest.raises(ConflictError, match="khôi phục nợ"):
        await _huy(pool, ca, v, l1)
    await khoi_phuc_no(
        pool, ql, xoa_no_id=x["xoa_no_id"], ly_do="Khách gọi lại nhận nợ"
    )
    await _huy(pool, ca, v, l1)
    assert await _con_no(pool, v) == 2000 * K


@THEO_LOP
async def test_kb3_kb4_tra_thieu_roi_hom_sau_tra_no(
    pool: asyncpg.Pool,  # noqa: F811
    lop: str,
) -> None:
    """MỘT dịch vụ 2.000k làm xong, khách trả 1.500k, ghi nợ, về. Hôm sau trả 500k:
    doanh thu không ghi thêm."""
    ca, ma = await _ca(pool, chinh=2000)
    v, o, so = await _luot(pool, ca, ma, lop)
    await _lam_xong(pool, ca, o["chinh"])
    await _tra(pool, ca, v, 1500)
    await CongNoService(pool).ghi(identity=ca.le_tan, visit_id=v, ly_do="Quên ví")
    await _ve(pool, ca, v)
    await so.het_ngay(Ngay(tien=1500, dt=2000, no=500))
    await _tra(pool, ca, v)
    await so.het_ngay(Ngay(tien=500))
    await so.ket_thuc()


@THEO_LOP
async def test_thu_du_roi_bs_them_dich_vu_hom_sau_tra_no(
    pool: asyncpg.Pool,  # noqa: F811
    lop: str,
) -> None:
    """Đã thu đủ 1.500k, BS thêm dịch vụ 500k rồi làm xong, ghi nợ, về. Hôm sau trả."""
    ca, ma = await _ca(pool, chinh=1500, them=500)
    v, o, so = await _luot(pool, ca, {"chinh": ma["chinh"]}, lop)
    await _lam_xong(pool, ca, o["chinh"])
    await _tra(pool, ca, v)
    them = (await _chi_dinh(pool, ca, v, [ma["them"]]))[ma["them"]]
    await _lam_xong(pool, ca, them)
    await CongNoService(pool).ghi(identity=ca.le_tan, visit_id=v, ly_do="Quên ví")
    await _ve(pool, ca, v)
    await so.het_ngay(Ngay(tien=1500, dt=2000, no=500))
    await _tra(pool, ca, v)
    await so.het_ngay(Ngay(tien=500))
    await so.ket_thuc()


async def test_huy_lan_cho_ck_khi_phan_thieu_da_xoa_no(pool: asyncpg.Pool) -> None:  # noqa: F811
    """CK 1.500k còn chờ, quản lý xoá 500k thiếu; huỷ lần chờ cũng phải khôi phục
    trước. Trong lúc chờ thì không thu nốt được (một lần chờ một lúc)."""
    ca, ma = await _ca(pool, a=2000)
    v, o, _so = await _luot(pool, ca, ma, "nghia_vu")
    l1 = await _tra(pool, ca, v, 1500, "TRANSFER")
    with pytest.raises(ConflictError, match="chờ xác minh"):
        await _tra(pool, ca, v)
    await _lam_xong(pool, ca, o["a"])
    await xoa_no(pool, await _quan_ly(pool, ca), visit_id=v, ly_do="Khách bỏ về")
    with pytest.raises(ConflictError, match="khôi phục nợ"):
        await PaymentService(pool).huy_cho_xac_minh(
            payment_cycle_id=l1,
            visit_id=v,
            kind="dich_vu",
            reason="Tiền chưa về, huỷ lần chờ",
            identity=ca.thu_ngan,
        )


async def test_giam_gia_cung_tra_thieu(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Giảm 200k trên 2.000k rồi trả 1.000k → còn 800k (không phải 1.000k)."""
    ca, ma = await _ca(pool, a=2000)
    v, _o, _so = await _luot(pool, ca, ma, "nghia_vu")
    await _tra(
        pool,
        ca,
        v,
        1000,
        discount_type="AMOUNT",
        discount_value=200 * K,
        discount_reason="Khách quen",
    )
    assert await _con_no(pool, v) == 800 * K


@pytest.mark.parametrize("rac", [0, -5, 1.5, float("nan"), float("inf"), True, "10"])
async def test_so_khach_tra_rac_thi_422(pool: asyncpg.Pool, rac: object) -> None:  # noqa: F811
    ca, ma = await _ca(pool, a=100)
    v, _o, _so = await _luot(pool, ca, ma, "nghia_vu")
    with pytest.raises(ValidationError):
        await PaymentService(pool).record_payment(
            visit_id=v,
            kind="dich_vu",
            amount=None,
            clinic_patient_id=None,
            identity=ca.thu_ngan,
            method="CASH",
            idempotency_key=_khoa(),
            thuc_thu=rac,
        )
    assert await _con_no(pool, v) == 100 * K
