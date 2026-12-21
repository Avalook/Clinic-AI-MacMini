"""T2 (Tuyền chốt 14/10/2026) — thu thuốc rồi khách về mà chưa giao ↔ sổ nợ.

Nửa "trả thuốc bắt chọn HOAN / DOI / GIU_LAI" (G4d · R3) đã xoá 03/12/2026 cùng đường
khách trả cũ: nay khách trả = một phiếu HOAN, tiền ghi ở sổ riêng `tien_hoan_thuoc`,
không còn nợ "phải trả thuốc" từ lần trả. Tệp còn giữ:

* sổ PHAI_TRA có khoản THUỐC = đã thu − đã hoàn − đã giao (thu rồi chưa giao mà
  khách về → nợ khách; giao đủ → hết);
* thu trước giao (CK chờ xác minh thì chưa giao được);
* lô hết hạn: khách trả về vẫn nhận.
"""

# ruff: noqa: F811 — fixture `q` được IMPORT từ CP1 (xem CP2).

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.events.catalogue import CONG_NO, SO_NO
from clinicai.services.checkout_service import CheckoutService
from clinicai.services.danh_sach_hoa_don_service import DanhSachHoaDonService
from clinicai.services.so_no_service import THUOC, so_du_hien_tai
from tests.chay_nguoi_dua_tin import chay_ben_nhan
from tests.services.khach_tra_moi import tra_thuoc
from tests.services.test_luot_kham_service_db import CLINIC
from tests.services.test_tien_thuoc_cp1_db import Quay, q  # noqa: F401
from tests.services.test_tien_thuoc_cp3_db import _giao, _san_sang, _thu
from tests.services.test_tien_thuoc_cp5_db import (  # noqa: F401
    _bat_kho_thuoc,
    _xuat,
)

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

GIA = 5_000  # đơn giá viên của _san_sang (cp3)


async def _ve(q: Quay) -> None:
    await CheckoutService(q.pool).close(
        identity=q.thu_ngan, visit_id=q.visit_id, ly_do_tu_dong="Cho khách về."
    )


async def _phai_tra_thuoc(q: Quay) -> int:
    async with q.pool.acquire() as conn:
        # Use the database clock, which also writes `closed_at`; host/DB drift can
        # put datetime.now(UTC) before checkout and incorrectly show zero due.
        # clock_timestamp() also avoids transaction-start time if this runs in a
        # transaction that began before checkout.
        luc = await conn.fetchval("SELECT clock_timestamp()")
        sd, _ = await so_du_hien_tai(conn, CLINIC, q.visit_id, luc)
    return sum(
        int(d["so_tien"]) for d in sd.chi_tiet.get("PHAI_TRA", []) if d["loai"] == THUOC
    )


async def _so_ghi_thuoc(q: Quay) -> int:
    """Phần THUỐC trong số dư PHAI_TRA cuối của SỔ ĐÃ GHI (bảng so_no) — thứ
    việc tồn / Khách còn nợ thật sự đọc; khác công thức sống `so_du_hien_tai`."""
    ct = await q.pool.fetchval(
        "SELECT chi_tiet FROM so_no WHERE visit_id = $1::uuid AND chieu = 'PHAI_TRA'"
        " ORDER BY seq DESC LIMIT 1",
        q.visit_id,
    )
    if ct is None:
        return 0
    ds = json.loads(ct) if isinstance(ct, str) else ct
    return sum(int(d["so_tien"]) for d in ds if d.get("loai") == THUOC)


async def _so_tra(q: Quay) -> int:
    return int(
        await q.pool.fetchval(
            "SELECT count(*) FROM drug_return WHERE visit_id = $1::uuid", q.visit_id
        )
    )


# ── T2: thu rồi chưa giao mà khách về ──────────────────────────────────────


async def test_t2_thu_chua_giao_khach_ve_la_no_khach_giao_sau_het(q: Quay) -> None:
    rx, _, lo = await _san_sang(q, 10, 100)
    await _thu(q)
    assert await _phai_tra_thuoc(q) == 0  # khách còn ở phòng khám
    await _ve(q)
    assert await _phai_tra_thuoc(q) == 10 * GIA
    await _giao(q, rx, lo, 6)
    assert await _phai_tra_thuoc(q) == 4 * GIA
    await _giao(q, rx, lo, 4)
    assert await _phai_tra_thuoc(q) == 0


async def _viec_ton_thuoc(q: Quay) -> list[tuple[str, int]]:
    async with q.pool.acquire() as conn:
        return [
            (t["loai"], t["so_tien"])
            for t in await DanhSachHoaDonService._viec_ton(conn, CLINIC, None, "thuoc")
            if t.get("visit_id") == q.visit_id
        ]


async def test_thu_thuoc_chua_giao_luot_dang_mo_khong_ra_viec_ton(q: Quay) -> None:
    """Báo động giả (14/10, nghi trên staging): thu tiền thuốc xong, GIAO sau vài
    phút — lượt còn MỞ thì sổ nợ và việc tồn không được báo "phải trả khách"."""
    rx, _, lo = await _san_sang(q, 10, 100)
    await _thu(q)
    await chay_ben_nhan(q.pool, CONG_NO, SO_NO)
    assert await _so_ghi_thuoc(q) == 0
    assert await _viec_ton_thuoc(q) == []
    await _giao(q, rx, lo, 10)
    await chay_ben_nhan(q.pool, CONG_NO, SO_NO)
    assert await _viec_ton_thuoc(q) == []


async def test_thu_thuoc_chua_giao_khach_ve_la_nhan_truoc_khong_len_viec_ton(
    q: Quay,
) -> None:
    """Tuyền chốt 21/12 (tài chính 3d): thuốc đã thu chưa giao = NHẬN TRƯỚC (còn
    giao được, chờ ở màn Nhà thuốc), không phải ví khách → không lên việc tồn."""
    rx, _, lo = await _san_sang(q, 10, 100)
    await _thu(q)
    await _ve(q)
    await chay_ben_nhan(q.pool, CONG_NO, SO_NO)
    assert await _viec_ton_thuoc(q) == []
    await _giao(q, rx, lo, 10)
    await chay_ben_nhan(q.pool, CONG_NO, SO_NO)
    assert await _viec_ton_thuoc(q) == []


async def test_dong_luot_truoc_roi_thu_thuoc_cung_ngay_khong_bao_dong_qua_dem_moi_no(
    q: Quay,
) -> None:
    """Check-out trước, khách quay lại quầy mua thuốc: cùng ngày = đang đứng chờ
    giao (không báo); qua nửa đêm mà vẫn chưa giao → nợ khách thật."""
    rx, _, lo = await _san_sang(q, 10, 100)
    # Thuốc kê mà quầy chưa ghi khách lấy không là nợ — khách về không cần ghi nợ.
    await _ve(q)
    await _thu(q)
    await chay_ben_nhan(q.pool, CONG_NO, SO_NO)
    assert await _phai_tra_thuoc(q) == 0
    assert await _so_ghi_thuoc(q) == 0
    assert await _viec_ton_thuoc(q) == []
    async with q.pool.acquire() as conn:
        sd, _ = await so_du_hien_tai(
            conn, CLINIC, q.visit_id, datetime.now(UTC) + timedelta(days=1)
        )
    assert sum(int(d["so_tien"]) for d in sd.chi_tiet["PHAI_TRA"]) == 10 * GIA
    await _giao(q, rx, lo, 10)
    assert await _phai_tra_thuoc(q) == 0


async def test_ck_cho_xac_minh_chua_giao_duoc_nen_chua_tra_duoc(q: Quay) -> None:
    """Ca biên "trả thuốc đã CK chờ xác minh": tiền còn chờ thì chưa giao được
    (luật thu trước giao) → không có lần giao để trả."""
    rx, _, lo = await _san_sang(q, 10, 100)
    await _thu(q, "TRANSFER")
    with pytest.raises(ConflictError, match="thu tiền thuốc trước"):
        await _giao(q, rx, lo, 4)


async def test_lo_het_han_khach_tra_ve_van_nhan_va_tinh_tien(q: Quay) -> None:
    """G3a chặn BÁN / GIAO lô hết hạn — trả về vẫn phải nhận (thuốc vật lý đã
    quay lại); lô ấy không bán lại được (luật G3a)."""
    rx, _, lo = await _san_sang(q, 10, 100)
    await _thu(q)
    await _giao(q, rx, lo, 5)
    await q.pool.execute(
        "UPDATE drug_batch SET expiry_date = current_date - 1 WHERE id = $1::uuid", lo
    )
    kq = await tra_thuoc(q.pool, q.duoc_si, await _xuat(q, rx), 2)
    assert kq["tong_tien"] == 2 * GIA
    assert await _so_tra(q) == 1
