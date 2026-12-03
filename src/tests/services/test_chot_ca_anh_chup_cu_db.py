"""Tiền mặt két đã TẮT HẲN (Tuyền 03/12/2026) — ảnh chụp chốt ca cũ vẫn mở được.

    scripts/test-nhanh.sh src/tests/services/test_chot_ca_anh_chup_cu_db.py

Ảnh chụp chốt ca lưu trước 03/12 có khoá ``ket_tien_mat``. Bảng
``ket_tien_mat_ca`` vẫn giữ, nhưng báo cáo không được trả lại khoá đó.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import asyncpg
import pytest

from clinicai.services.bao_cao_cuoi_ngay_service import BaoCaoCuoiNgayService
from clinicai.services.chot_so_ca_service import ChotSoCaService
from tests.services.test_check_in_lai_sau_hoan_tac_db import pool  # noqa: F401
from tests.services.test_chot_so_ca_db import _co_so_rieng, _ql
from tests.services.test_thu_tien_xep_phong_mang_sang_db import _dung

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def test_anh_chup_cu_co_ket_tien_mat_bi_bo_qua(
    pool: asyncpg.Pool,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ca = await _dung(pool)
    ql = _ql(ca)
    cs = await _co_so_rieng(pool)
    ngay = (date.today() - timedelta(days=404)).isoformat()
    goc = BaoCaoCuoiNgayService.bao_cao

    async def chup_kieu_cu(self: BaoCaoCuoiNgayService, **kw: Any) -> dict[str, Any]:
        bc = await goc(self, **kw)
        return {**bc, "ket_tien_mat": [{"ten_ca": "Tối", "quy_dau": 1_000_000}]}

    monkeypatch.setattr(BaoCaoCuoiNgayService, "bao_cao", chup_kieu_cu)
    k = await ChotSoCaService(pool).chot(identity=ql, ngay=ngay, ca="TOI", co_so=cs)
    monkeypatch.setattr(BaoCaoCuoiNgayService, "bao_cao", goc)
    co_khoa = await pool.fetchval(
        "SELECT so_lieu ? 'ket_tien_mat' FROM chot_so_ca WHERE id = $1::uuid", k["id"]
    )
    assert co_khoa is True  # đúng là ảnh chụp kiểu cũ
    bc = await BaoCaoCuoiNgayService(pool).bao_cao(
        identity=ql, tu=ngay, den=ngay, co_so=cs, ca="TOI"
    )
    assert bc["chot"]["id"] == k["id"]
    assert "ket_tien_mat" not in bc
