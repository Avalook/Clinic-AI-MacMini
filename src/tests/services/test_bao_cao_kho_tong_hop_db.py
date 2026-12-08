"""Báo cáo tổng hợp kho thuốc (08/12/2026) — lệnh thật: nhập KHO → chuyển QUẦY → bán.

Chạy ở cơ sở riêng của fixture `co` (công tắc tách kho/quầy theo cơ sở) nên báo
cáo chỉ thấy thuốc của bài này.
"""

from __future__ import annotations

# ruff: noqa: F811 — fixture q, co được import.
from datetime import timedelta
from typing import Any

import pytest

from clinicai.core.clock import hom_nay_vn
from clinicai.services.pharmacy_service import PharmacyService
from clinicai.services.thuoc.bao_cao_tong_hop import bao_cao_tong_hop
from tests.services.test_kho_quay_db import (  # noqa: F401
    Co,
    _bat,
    _chuyen,
    _don,
    _id_dich,
    _nhap_kho,
    co,
)
from tests.services.test_tien_thuoc_cp1_db import q  # noqa: F401
from tests.services.test_tien_thuoc_cp3_db import _thu

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _giao_bang_nut(monkeypatch: pytest.MonkeyPatch) -> None:
    # Giống test_kho_quay_db: tắt tự giao khi thu, thu không cần kho.
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "0")
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0")


def _so(kq: dict[str, Any], ma: str) -> list[tuple[float, ...]]:
    (bang,) = [b for b in kq["bang"] if b["ma"] == ma]
    return [
        tuple(float(d[k]) for k in ("dau", "nhap", "xuat", "khac", "cuoi"))
        for d in bang["dong"]
    ]


async def test_nhap_chuyen_ban_trong_ngay_ra_ba_bang(co: Co) -> None:
    rx, drug = await _don(co, 3)
    await _bat(co)
    lo = await _nhap_kho(co, drug, 20, ma="TH-LO-1")
    quay = _id_dich(await _chuyen(co, lo, 8))
    await _thu(co.q)
    await PharmacyService(co.q.pool).cap_phat(
        identity=co.ds, prescription_id=rx, drug_batch_id=quay, so_luong=3
    )
    hom_nay = hom_nay_vn().isoformat()
    kq = await bao_cao_tong_hop(co.q.pool, identity=co.ds, tu=hom_nay, den=hom_nay)

    assert (kq["tu"], kq["den"]) == (hom_nay, hom_nay)
    assert _so(kq, "kho") == [(0, 20, 8, 0, 12)]
    assert _so(kq, "quay") == [(0, 8, 3, 0, 5)]
    # Tổng = cùng lô cộng hai nơi; chuyển nội bộ không phải nhập / xuất.
    assert _so(kq, "tong") == [(0, 20, 3, 0, 17)]
    (dong,) = next(b for b in kq["bang"] if b["ma"] == "tong")["dong"]
    assert dong["so_lo"] == "TH-LO-1" and dong["don_vi"] == "viên"
    assert [b["co_khac"] for b in kq["bang"]] == [False, False, False]

    # Hôm qua: chưa có gì → ba bảng rỗng (lô tồn 0 lúc ấy, không phát sinh).
    hom_qua = (hom_nay_vn() - timedelta(days=1)).isoformat()
    cu = await bao_cao_tong_hop(co.q.pool, identity=co.ds, tu=hom_qua, den=hom_qua)
    assert [b["dong"] for b in cu["bang"]] == [[], [], []]

    # Ngày mai: không phát sinh, tồn đầu = tồn cuối hôm nay.
    mai = (hom_nay_vn() + timedelta(days=1)).isoformat()
    sau = await bao_cao_tong_hop(co.q.pool, identity=co.ds, tu=mai, den=mai)
    assert _so(sau, "tong") == [(17, 0, 0, 0, 17)]


@pytest.mark.parametrize("rac", ["", "abc", "2026-02-31", None, "9999-99-99"])
async def test_ngay_rac_ve_hom_nay_khong_nem(co: Co, rac: Any) -> None:
    kq = await bao_cao_tong_hop(co.q.pool, identity=co.ds, tu=rac, den=rac)
    assert kq["tu"] == kq["den"] == hom_nay_vn().isoformat()
    assert [b["ma"] for b in kq["bang"]] == ["kho", "quay", "tong"]
