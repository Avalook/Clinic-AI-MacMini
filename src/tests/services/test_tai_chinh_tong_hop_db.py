"""Cửa tổng hợp tài chính một kỳ (kế hoạch 4.7, chặng 4).

    scripts/test-nhanh.sh src/tests/services/test_tai_chinh_tong_hop_db.py

Phép cân trên sổ thật được kiểm ở khung KB (``tests/tai_chinh_kb.SoKB.ket_thuc``,
từng ngày của chín kịch bản). Ở đây: hàm thuần, ngày rác, cắt quyền ở máy chủ, và
khuôn trả về khớp ``response_model``.
"""

from __future__ import annotations

from datetime import timedelta

import asyncpg
import pytest

from clinicai.api.exceptions import ValidationError
from clinicai.api.v1.routers.tai_chinh_tong_hop import TongHopKy
from clinicai.core.clock import hom_nay_vn
from clinicai.core.exceptions import SafetyGateError
from clinicai.services.tai_chinh.doc.nghia_vu import SoDu
from clinicai.services.tai_chinh.doc.tong_hop import (
    TRAN_NGAY,
    can_theo_khach,
    cong_so_du,
    khung_ky,
    lech_khach,
    tong_hop_tai_chinh,
)
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    pool,
)
from tests.services.test_luot_kham_service_db import _nguoi
from tests.services.test_thu_tien_xep_phong_mang_sang_db import _dung

K = 1000
O = SoDu(0, 0, 0, 0, 0)  # noqa: E741 — số dư rỗng, đọc như chữ "O" trong bảng KB


def test_kb1_chi_a_can() -> None:
    """KB1: thực thu 2.300k = DT 1.800k + ví 500k (nợ 0)."""
    assert lech_khach(2300 * K, 1800 * K, O, SoDu(500 * K, 0, 0, 0)) == 0
    # Thiếu dòng ví (sự kiện hoàn bị nuốt) → lệch đúng 500k.
    assert lech_khach(2300 * K, 1800 * K, O, O) == 500 * K


def test_xoa_no_va_khach_no_vao_phuong_trinh() -> None:
    """KB3: làm 2.000k trả 1.500k → nợ 500k. KB10: xoá nợ 500k không có tiền."""
    assert lech_khach(1500 * K, 2000 * K, O, SoDu(0, 0, 0, 500 * K)) == 0
    no = SoDu(0, 0, 0, 500 * K)
    assert lech_khach(0, 0, no, SoDu(0, 0, 0, 0, 500 * K)) == 0


def test_can_theo_khach_chi_tra_khach_lech() -> None:
    lech = can_theo_khach(
        {"a": 100, "b": 50},
        {"a": 100, "c": 30},
        {},
        {"c": SoDu(0, 0, 0, 30)},
    )
    assert lech == {"b": 50}
    assert cong_so_du([SoDu(1, 2, 3, 4, 5), SoDu(1, 1, 1, 1, 1)]) == SoDu(2, 3, 4, 5, 6)
    assert cong_so_du([]) == O


@pytest.mark.parametrize("rac", [None, "", "abc", "2026-13-45", 123, "20261222"])
def test_ngay_rac_thanh_hom_nay_khong_nem(rac: object) -> None:
    _, _, a, b = khung_ky(rac, rac)
    assert a == b == hom_nay_vn()


def test_khoang_sai_tra_422() -> None:
    hom_nay = hom_nay_vn()
    with pytest.raises(ValidationError):
        khung_ky(hom_nay.isoformat(), (hom_nay - timedelta(days=1)).isoformat())
    with pytest.raises(ValidationError):
        khung_ky((hom_nay - timedelta(days=TRAN_NGAY)).isoformat(), hom_nay.isoformat())
    tu, den, _, _ = khung_ky(
        (hom_nay - timedelta(days=TRAN_NGAY - 1)).isoformat(), hom_nay.isoformat()
    )
    assert den - tu == timedelta(days=TRAN_NGAY)


@pytest.mark.db
@pytest.mark.asyncio
async def test_quan_ly_xem_duoc_le_tan_khong(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca = await _dung(pool)
    async with pool.acquire() as conn:
        ql = await _nguoi(conn, ca.loc, "MANAGEMENT")
    kq = await tong_hop_tai_chinh(pool, ql, tu=None, den=None)
    TongHopKy.model_validate(kq)  # khuôn đúng response_model
    assert kq["tu"] == kq["den"] == hom_nay_vn().isoformat()
    # Lễ tân có "Xem báo cáo" (cuối ngày) nhưng không có "Xem tài chính đầy đủ".
    with pytest.raises(SafetyGateError):
        await tong_hop_tai_chinh(pool, ca.le_tan, tu=None, den=None)
