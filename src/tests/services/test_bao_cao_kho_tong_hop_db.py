"""Báo cáo tổng hợp kho thuốc (08/12/2026) — lệnh thật trên sổ: nhập, chuyển KHO ↔ QUẦY,
hoàn tác chuyển, giao, hoàn tác giao, khách trả; cơ sở tách và chưa tách kho/quầy.

Mỗi bài còn đối chiếu với "Báo cáo kho" (`xuat_nhap_ton`): cộng bảng Tổng theo thuốc
phải bằng đúng dòng XNT của thuốc ấy — hai báo cáo cùng một sổ (`SO_THEO_LO`).

Chạy ở cơ sở riêng của fixture `co` (công tắc tách kho/quầy theo cơ sở) nên báo
cáo chỉ thấy thuốc của bài này.
"""

from __future__ import annotations

# ruff: noqa: F811 — fixture q, co được import.
import uuid
from datetime import timedelta
from typing import Any

import pytest

from clinicai.core.clock import hom_nay_vn
from clinicai.services import kho_thuoc_service as kho
from clinicai.services.pharmacy_service import PharmacyService
from clinicai.services.thuoc.bao_cao_tong_hop import bao_cao_tong_hop
from tests.services.khach_tra_moi import tra_thuoc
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

_NAM_SO = ("dau", "nhap", "xuat", "khac", "cuoi")


@pytest.fixture(autouse=True)
def _giao_bang_nut(monkeypatch: pytest.MonkeyPatch) -> None:
    # Giống test_kho_quay_db: tắt tự giao khi thu, thu không cần kho.
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "0")
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0")


def _bang(kq: dict[str, Any], ma: str) -> dict[str, Any]:
    return next(b for b in kq["bang"] if b["ma"] == ma)


def _so(kq: dict[str, Any], ma: str) -> list[tuple[float, ...]]:
    return [tuple(float(d[k]) for k in _NAM_SO) for d in _bang(kq, ma)["dong"]]


async def _hom_nay(co: Co, drug: str) -> dict[str, Any]:
    """Báo cáo hôm nay + đối chiếu bảng Tổng với Báo cáo kho của thuốc `drug`."""
    ngay = hom_nay_vn().isoformat()
    kq = await bao_cao_tong_hop(co.q.pool, identity=co.ds, tu=ngay, den=ngay)
    xnt = await kho.xuat_nhap_ton(co.q.pool, identity=co.ds, tu=ngay, den=ngay)
    (dong_xnt,) = [d for d in xnt["dong"] if d["drug_catalog_id"] == drug]
    tong = [d for d in _bang(kq, "tong")["dong"] if d["drug_catalog_id"] == drug]
    cong = [float(sum(d[k] for d in tong)) for k in ("dau", "nhap", "xuat", "cuoi")]
    cot_xnt = ("ton_dau", "nhap", "xuat", "ton_cuoi")
    assert cong == [float(dong_xnt[k]) for k in cot_xnt]
    return kq


async def _giao(co: Co, rx: str, lo_quay: str, so: int) -> str:
    """Giao `so` từ lô quầy, trả id dòng sổ DISPENSE vừa ghi."""
    await PharmacyService(co.q.pool).cap_phat(
        identity=co.ds, prescription_id=rx, drug_batch_id=lo_quay, so_luong=so
    )
    return str(
        await co.q.pool.fetchval(
            "SELECT id::text FROM inventory_txn WHERE ref_id = $1::uuid"
            " AND txn_type = 'DISPENSE' ORDER BY performed_at DESC, id DESC LIMIT 1",
            rx,
        )
    )


async def test_nhap_chuyen_ban_trong_ngay_ra_ba_bang(co: Co) -> None:
    rx, drug = await _don(co, 3)
    await _bat(co)
    lo = await _nhap_kho(co, drug, 20, ma="TH-LO-1")
    quay = _id_dich(await _chuyen(co, lo, 8))
    await _thu(co.q)
    await _giao(co, rx, quay, 3)
    kq = await _hom_nay(co, drug)

    assert _so(kq, "kho") == [(0, 20, 8, 0, 12)]
    assert _so(kq, "quay") == [(0, 8, 3, 0, 5)]
    # Tổng = cùng lô cộng hai nơi; chuyển nội bộ không phải nhập / xuất.
    assert _so(kq, "tong") == [(0, 20, 3, 0, 17)]
    (dong,) = _bang(kq, "tong")["dong"]
    assert dong["so_lo"] == "TH-LO-1" and dong["don_vi"] == "viên"
    # Không có điều chỉnh / huỷ / trả → không cột "Khác", cột đúng mẫu.
    assert [b["co_khac"] for b in kq["bang"]] == [False, False, False]
    assert [c["nhan"] for c in _bang(kq, "quay")["cot"]] == [
        "Đầu",
        "Kho->Quầy",
        "Xuất bán",
        "Cuối",
    ]

    # Hôm qua: chưa có gì → ba bảng rỗng (lô nhập hôm nay, hôm qua chưa có).
    hom_qua = (hom_nay_vn() - timedelta(days=1)).isoformat()
    cu = await bao_cao_tong_hop(co.q.pool, identity=co.ds, tu=hom_qua, den=hom_qua)
    assert [b["dong"] for b in cu["bang"]] == [[], [], []]

    # Ngày mai: không phát sinh, tồn đầu = tồn cuối hôm nay.
    mai = (hom_nay_vn() + timedelta(days=1)).isoformat()
    sau = await bao_cao_tong_hop(co.q.pool, identity=co.ds, tu=mai, den=mai)
    assert _so(sau, "tong") == [(17, 0, 0, 0, 17)]


async def test_hoan_tac_chuyen_kho_tra_lai_nhu_chua_chuyen(co: Co) -> None:
    drug = (await _don(co, 1))[1]
    await _bat(co)
    lo = await _nhap_kho(co, drug, 10)
    phieu = await _chuyen(co, lo, 6)
    await kho.hoan_tac_chuyen(
        co.q.pool, identity=co.ds, khoa_gui=uuid.uuid4().hex, phieu_id=phieu["id"]
    )
    kq = await _hom_nay(co, drug)
    assert _so(kq, "kho") == [(0, 10, 0, 0, 10)]  # ra 6, về 6 → xuất quầy ròng 0
    assert _so(kq, "quay") == [(0, 0, 0, 0, 0)]  # vào 6, ra 6 → còn dòng 0
    assert _so(kq, "tong") == [(0, 10, 0, 0, 10)]


async def test_quay_ban_het_hom_sau_van_hien_dong_0(co: Co) -> None:
    rx, drug = await _don(co, 3)
    await _bat(co)
    quay = _id_dich(await _chuyen(co, await _nhap_kho(co, drug, 3), 3))
    await _thu(co.q)
    await _giao(co, rx, quay, 3)
    mai = (hom_nay_vn() + timedelta(days=1)).isoformat()
    kq = await bao_cao_tong_hop(co.q.pool, identity=co.ds, tu=mai, den=mai)
    for bang in ("kho", "quay", "tong"):
        assert _so(kq, bang) == [(0, 0, 0, 0, 0)]


async def test_hoan_tac_giao_thi_xuat_ban_rong_bang_0(co: Co) -> None:
    rx, drug = await _don(co, 3)
    await _bat(co)
    quay = _id_dich(await _chuyen(co, await _nhap_kho(co, drug, 10), 5))
    await _thu(co.q)
    txn = await _giao(co, rx, quay, 3)
    await PharmacyService(co.q.pool).hoan_tac_giao(
        identity=co.ds, dispense_txn_id=txn, ly_do="Giao nhầm khách"
    )
    kq = await _hom_nay(co, drug)
    assert _so(kq, "quay") == [(0, 5, 0, 0, 5)]
    assert _so(kq, "tong") == [(0, 10, 0, 0, 10)]


async def test_khach_tra_vao_cot_khac_cua_quay_va_tong(co: Co) -> None:
    rx, drug = await _don(co, 3)
    await _bat(co)
    quay = _id_dich(await _chuyen(co, await _nhap_kho(co, drug, 10), 5))
    await _thu(co.q)
    txn = await _giao(co, rx, quay, 3)
    await tra_thuoc(co.q.pool, co.ds, txn, 2, noi_ve="QUAY")
    kq = await _hom_nay(co, drug)
    assert _so(kq, "kho") == [(0, 10, 5, 0, 5)]
    assert _so(kq, "quay") == [(0, 5, 3, 2, 4)]
    assert _so(kq, "tong") == [(0, 10, 3, 2, 9)]
    assert [b["co_khac"] for b in kq["bang"]] == [False, True, True]
    # Máy chủ chen cột "Khác" trước "Cuối", kèm câu giải thích.
    cot = _bang(kq, "quay")["cot"]
    assert [c["ma"] for c in cot] == ["dau", "nhap", "xuat", "khac", "cuoi"]
    assert cot[3]["goi_y"]


async def test_co_so_chua_tach_nhap_thang_quay_vao_cot_khac(co: Co) -> None:
    drug = (await _don(co, 1))[1]
    await _nhap_kho(co, drug, 10)  # chưa bật tách → lô nằm ở QUẦY
    kq = await _hom_nay(co, drug)
    assert _so(kq, "kho") == []
    assert _so(kq, "quay") == [(0, 0, 0, 10, 10)]
    assert _so(kq, "tong") == [(0, 10, 0, 0, 10)]


@pytest.mark.parametrize("rac", ["", "abc", "2026-02-31", None, "9999-99-99"])
async def test_ngay_rac_ve_hom_nay_khong_nem(co: Co, rac: Any) -> None:
    kq = await bao_cao_tong_hop(co.q.pool, identity=co.ds, tu=rac, den=rac)
    assert kq["tu"] == kq["den"] == hom_nay_vn().isoformat()
    assert [b["ma"] for b in kq["bang"]] == ["kho", "quay", "tong"]
