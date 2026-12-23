"""Phần bù nợ tự động không được làm phồng tệp hoá đơn và báo cáo cuối ngày.

    scripts/test-nhanh.sh src/tests/services/test_bu_no_to_giay_db.py

Lần bù là tiền khách ĐÃ đưa, chuyển từ món bỏ sang món còn thiếu — không phải tiền
mới. Tệp hoá đơn, bảng theo người thu phải bằng đúng tiền khách thật sự để lại.
"""

# ruff: noqa: F811 — fixture pool được import từ bộ test đang có.

from __future__ import annotations

from dataclasses import replace
from typing import Any

import asyncpg
import pytest

from clinicai.api.identity import ClinicRole
from clinicai.services.bao_cao_cuoi_ngay_service import BaoCaoCuoiNgayService
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.xuat_hoa_don_service import XuatHoaDonService
from tests.services.test_bu_no_cung_luot_db import K, _bo, _dung
from tests.services.test_check_in_lai_sau_hoan_tac_db import pool  # noqa: F401
from tests.services.test_thu_mot_phan_db import _tra
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _to_giay(pool: asyncpg.Pool, ca: Ca, v: str) -> dict[str, Any]:
    ql = replace(ca.thu_ngan, role=ClinicRole.MANAGEMENT)
    ma = {
        str(r["id"])
        for r in await pool.fetch(
            "SELECT payment_cycle_id AS id FROM payment_cycle"
            " WHERE visit_id = $1::uuid",
            v,
        )
    }
    hd = await XuatHoaDonService(pool).xem(identity=ql)
    bc = await BaoCaoCuoiNgayService(pool).bao_cao(identity=ql)
    return {
        "tep": sum(h["tong"] for h in hd["hoa_don"] if h["payment_cycle_id"] in ma),
        "nguoi": sum(n["thu"] - n["huy"] for n in bc["theo_nguoi_thu"]),
        "thu": bc["tong"]["thu"] - bc["tong"]["huy"],
        "khop": bc["tai_chinh"]["dong_tien"]["khop"],
        "hang": sum(
            int(n["tong"]["doanh_thu"]) for n in (bc.get("hang_hoa") or {}).values()
        ),
    }


async def test_bu_no_khong_phong_so(pool: asyncpg.Pool) -> None:
    """a 250k, b 200k; trả 250k (b đủ, a thiếu 200k); bỏ b: 200k bù a. Tiền thật 250k
    trên mọi tờ giấy. Bỏ nốt a, trả lại hết: tệp hoá đơn về 0."""
    ca, _ma, v, o, _ = await _dung(pool, "ba", a=250, b=200)
    truoc = await _to_giay(pool, ca, v)
    await _tra(pool, ca, v, 250)
    tra = await _to_giay(pool, ca, v)
    assert tra["tep"] == 250 * K
    await _bo(pool, ca, o["b"])
    bu = await _to_giay(pool, ca, v)
    assert bu["tep"] == 250 * K, "tệp hoá đơn tính phần bù là tiền mới"
    assert bu["nguoi"] - truoc["nguoi"] == 250 * K, "bảng người thu phồng"
    assert bu["thu"] - truoc["thu"] == 250 * K
    assert bu["hang"] - truoc["hang"] == 250 * K, "doanh thu hàng hoá phồng"
    assert bu["khop"] == truoc["khop"]
    await _bo(pool, ca, o["a"])
    await HoanTienService(pool).hoan_tien_thua(identity=ca.thu_ngan, visit_id=v)
    assert (await _to_giay(pool, ca, v))["tep"] == 0, "đã trả lại hết tiền"
