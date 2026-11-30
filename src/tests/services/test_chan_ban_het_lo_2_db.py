"""Chỉ bán thuốc có lô (30/11) — phần soát độc lập: dòng KHOÁ không phải "khách bỏ",
dấu hoá đơn chỉ đổi khi dòng chuyển khoá/mở, chuyển khoản chờ có dòng khoá.

    scripts/test-nhanh.sh src/tests/services/test_chan_ban_het_lo_2_db.py
"""

# ruff: noqa: F811 — fixture `q` được IMPORT.

from __future__ import annotations

import json
from typing import Any

import pytest

from clinicai.services.pharmacy_service import PharmacyService
from tests.services.test_tien_thuoc_cp1_db import (  # noqa: F401
    Quay,
    _don,
    _hd,
    _nhap_lo,
    _thuoc,
    q,
)
from tests.services.test_tien_thuoc_cp3_db import _thu, _xac_minh

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _mac_dinh_prod(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0")
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "1")


async def _dong(q: Quay, thuoc: str, so: int) -> str:
    rx = await _don(q, so)
    await PharmacyService(q.pool).xac_dinh_thuoc(
        identity=q.duoc_si, prescription_id=rx, drug_catalog_id=thuoc
    )
    return rx


async def _bo(q: Quay) -> dict[str, dict[str, Any]]:
    rows = await q.pool.fetch(
        "SELECT payload FROM domain_event WHERE event_type = 'medicine.declined'"
        " AND aggregate_id = $1::uuid",
        q.visit_id,
    )
    ra = [json.loads(r["payload"]) if isinstance(r["payload"], str) else r["payload"]
          for r in rows]  # fmt: skip
    return {e["prescription_id"]: e for e in ra}


async def _ba_dong_mot_het(q: Quay) -> tuple[str, str, str]:
    a, b = await _thuoc(q, 5_000, f"A {q.duoi}"), await _thuoc(q, 7_000, f"B {q.duoi}")
    c = await _thuoc(q, 9_000, f"C {q.duoi}")
    await _nhap_lo(q, a, 10)
    await _nhap_lo(q, b, 10)
    return await _dong(q, a, 2), await _dong(q, b, 3), await _dong(q, c, 1)


async def test_dong_khoa_khong_phat_khach_bo_tien_mat(q: Quay) -> None:
    rx_a, rx_b, rx_c = await _ba_dong_mot_het(q)
    await q.pool.execute(  # khách lấy bớt dòng B: 2/3 — vẫn là "lấy bớt" như cũ
        "UPDATE prescription SET purchased_qty = 2 WHERE id = $1::uuid", rx_b
    )
    await _thu(q)
    bo = await _bo(q)
    assert rx_c not in bo  # hết hàng ≠ khách bỏ
    assert set(bo) == {rx_b} and (bo[rx_b]["so_ke"], bo[rx_b]["so_mua"]) == ("3", "2")
    assert rx_a not in bo


async def test_chuyen_khoan_cho_co_dong_khoa_xac_minh_dung_tien_khong_bo(
    q: Quay,
) -> None:
    rx_a, rx_b, rx_c = await _ba_dong_mot_het(q)
    cho = await _thu(q, "TRANSFER")
    assert cho["status"] == "PENDING_VERIFICATION"
    so = await q.pool.fetchval(
        "SELECT amount FROM payment_cycle WHERE payment_cycle_id = $1::uuid",
        cho["payment_cycle_id"],
    )
    assert so == 2 * 5_000 + 3 * 7_000
    xm = await _xac_minh(q, cho["payment_cycle_id"])
    lan = await q.pool.fetchrow(
        "SELECT status, can_doi_soat FROM payment_cycle"
        " WHERE payment_cycle_id = $1::uuid",
        cho["payment_cycle_id"],
    )
    assert (lan["status"], lan["can_doi_soat"]) == ("PAID", False), xm
    assert await _bo(q) == {}


async def test_da_thu_ma_giao_bi_tu_choi_thi_vao_kho_loi(
    q: Quay, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lưới an toàn: lẽ ra không xảy ra (dòng thiếu đã khoá trước khi thu). Nếu có —
    PAID mà giao từ chối — phải vào kho lỗi `loi_nhom`, không chỉ nằm trong log."""
    from clinicai.api.exceptions import ConflictError
    from clinicai.services.tu_giao_khi_thu import VI_TRI_THU_KHONG_GIAO

    thuoc = await _thuoc(q)
    await _nhap_lo(q, thuoc, 5)
    rx = await _dong(q, thuoc, 2)

    def _tu_choi(*_a: object, **_k: object) -> list[Any]:
        raise ConflictError("Hết ở quầy và kho — giả lập")

    monkeypatch.setattr("clinicai.services.pharmacy_service.chon_lo_giao", _tu_choi)
    truoc = await q.pool.fetchval(
        "SELECT coalesce(sum(so_lan), 0) FROM loi_nhom WHERE vi_tri = $1",
        VI_TRI_THU_KHONG_GIAO,
    )
    kq = await _thu(q)
    assert kq["status"] == "PAID"
    assert [x["prescription_id"] for x in kq["tu_giao_bo_qua"]] == [rx]
    sau = await q.pool.fetchval(
        "SELECT coalesce(sum(so_lan), 0) FROM loi_nhom WHERE vi_tri = $1",
        VI_TRI_THU_KHONG_GIAO,
    )
    assert sau == truoc + 1


async def test_dau_hoa_don_chi_doi_khi_dong_chuyen_khoa_mo(q: Quay) -> None:
    thuoc = await _thuoc(q)
    lo = await _nhap_lo(q, thuoc, 3)
    await _dong(q, thuoc, 5)
    hd3 = await _hd(q, "thuoc")
    assert (hd3.dong_khoa[0].ly_do_khoa or "").startswith("Chỉ còn 3")
    await q.pool.execute(  # tồn 3 → 2, dòng vẫn khoá
        "INSERT INTO inventory_txn (clinic_id, drug_batch_id, txn_type, quantity,"
        " reason, performed_by_staff_id) SELECT clinic_id, id, 'ADJUST', -1,"
        " 'Kiểm kê thử', $2::uuid FROM drug_batch WHERE id = $1::uuid",
        lo,
        q.duoc_si.staff_id,
    )
    hd2 = await _hd(q, "thuoc")
    assert (hd2.dong_khoa[0].ly_do_khoa or "").startswith("Chỉ còn 2")
    assert hd2.revision == hd3.revision  # số đổi, trạng thái khoá không đổi

    # Nhập hàng → dòng MỞ: dấu đổi, thu được đúng tiền.
    await _nhap_lo(q, thuoc, 10)
    hd_mo = await _hd(q, "thuoc")
    assert hd_mo.dong_khoa == [] and hd_mo.tong == 5 * 5_000
    assert hd_mo.revision != hd2.revision
    assert (await _thu(q))["status"] == "PAID"
