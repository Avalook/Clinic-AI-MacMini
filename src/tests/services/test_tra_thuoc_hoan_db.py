"""T2 (Tuyền chốt 14/10/2026) — thu thuốc rồi chưa giao ↔ phòng khám nợ khách.

Nửa "trả thuốc bắt chọn HOAN / DOI / GIU_LAI" (G4d · R3) đã xoá 03/12/2026 cùng đường
khách trả cũ: nay khách trả = một phiếu HOAN, tiền ghi ở sổ riêng `tien_hoan_thuoc`,
không còn nợ "phải trả thuốc" từ lần trả. Tệp còn giữ:

* thuốc đã thu là DOANH THU lúc thu (kế hoạch tài chính T1 — thu = giao từ
  16/11), không phải phòng khám nợ khách dù quầy chưa bấm giao; thuốc chờ giao
  theo dõi ở màn Nhà thuốc. Chiều PHAI_TRA THUỐC của sổ nợ cũ (khách về mà chưa
  giao → nợ khách) ngừng ghi từ chặng 4; không lên việc tồn (chỉ đọc ví);
* thu trước giao (CK chờ xác minh thì chưa giao được);
* lô hết hạn: khách trả về vẫn nhận.
"""

# ruff: noqa: F811 — fixture `q` được IMPORT từ CP1 (xem CP2).

from __future__ import annotations

import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.events.catalogue import CONG_NO, SO_NO
from clinicai.services.checkout_service import CheckoutService
from clinicai.services.danh_sach_hoa_don_service import DanhSachHoaDonService
from tests.chay_nguoi_dua_tin import chay_ben_nhan
from tests.no_khach_luot import no_khach_luot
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


async def _so_ghi_phai_tra(q: Quay) -> int:
    """Số dòng PHAI_TRA sổ nợ cũ ghi cho lượt — chặng 4 ngừng ghi, luôn 0."""
    return int(
        await q.pool.fetchval(
            "SELECT count(*) FROM so_no WHERE visit_id = $1::uuid"
            " AND chieu = 'PHAI_TRA'",
            q.visit_id,
        )
    )


async def _so_tra(q: Quay) -> int:
    return int(
        await q.pool.fetchval(
            "SELECT count(*) FROM drug_return WHERE visit_id = $1::uuid", q.visit_id
        )
    )


# ── T2: thu rồi chưa giao mà khách về ──────────────────────────────────────


async def test_t2_thu_thuoc_la_doanh_thu_khong_no_khach_du_chua_giao(q: Quay) -> None:
    """T1: thu thuốc = ghi nhận lúc thu. Khách về khi quầy chưa bấm giao không
    sinh "phòng khám nợ khách" (trước chặng 4 sổ nợ ghi PHAI_TRA 10 viên)."""
    rx, _, lo = await _san_sang(q, 10, 100)
    await _thu(q)
    await _ve(q)
    await chay_ben_nhan(q.pool, CONG_NO, SO_NO)
    assert await no_khach_luot(q.pool, q.visit_id) == 0
    assert await _so_ghi_phai_tra(q) == 0
    await _giao(q, rx, lo, 6)
    await _giao(q, rx, lo, 4)
    assert await no_khach_luot(q.pool, q.visit_id) == 0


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
    assert await _so_ghi_phai_tra(q) == 0
    assert await _viec_ton_thuoc(q) == []
    await _giao(q, rx, lo, 10)
    await chay_ben_nhan(q.pool, CONG_NO, SO_NO)
    assert await _viec_ton_thuoc(q) == []


async def test_thu_thuoc_chua_giao_khach_ve_khong_len_viec_ton(
    q: Quay,
) -> None:
    """Tuyền chốt 21/12 (tài chính 3d): việc tồn chỉ đọc ví khách; thuốc đã thu
    chưa giao chờ ở màn Nhà thuốc, không phải ví → không lên việc tồn."""
    rx, _, lo = await _san_sang(q, 10, 100)
    await _thu(q)
    await _ve(q)
    await chay_ben_nhan(q.pool, CONG_NO, SO_NO)
    assert await _viec_ton_thuoc(q) == []
    await _giao(q, rx, lo, 10)
    await chay_ben_nhan(q.pool, CONG_NO, SO_NO)
    assert await _viec_ton_thuoc(q) == []


async def test_dong_luot_truoc_roi_thu_thuoc_khong_bao_dong(q: Quay) -> None:
    """Check-out trước, khách quay lại quầy mua thuốc: không bao giờ thành việc
    tồn "phải trả khách" — luật "cùng ngày không báo, qua đêm mới nợ" của chiều
    PHAI_TRA cũ không còn cần (chặng 4, T1)."""
    rx, _, lo = await _san_sang(q, 10, 100)
    # Thuốc kê mà quầy chưa ghi khách lấy không là nợ — khách về không cần ghi nợ.
    await _ve(q)
    await _thu(q)
    await chay_ben_nhan(q.pool, CONG_NO, SO_NO)
    assert await _so_ghi_phai_tra(q) == 0
    assert await _viec_ton_thuoc(q) == []
    assert await no_khach_luot(q.pool, q.visit_id) == 0
    await _giao(q, rx, lo, 10)
    assert await no_khach_luot(q.pool, q.visit_id) == 0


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
