"""Bàn khám tìm được dịch vụ bằng TÊN CŨ (Tuyền 18/12/2026, PR2 đổi tên dịch vụ).

Ô tìm ở bàn khám lọc trên danh mục `tham-chieu` (máy chủ gửi một lần). Máy chủ
phải gửi kèm `ten_cu` cho MỌI mục có mã — cả mục phiếu giấy, ngăn "danh mục
phòng khám" và thủ thuật điều trị — để màn dò được tên cũ và hiện
"Trước đây: …". Đổi tên ở Bảng giá thì lần mở phiếu sau thấy ngay.

    scripts/test-nhanh.sh -m db src/tests/services/test_tim_ten_cu_ban_kham_db.py
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from clinicai.services.config_service import PriceListService
from clinicai.services.phieu_kham_service import PhieuKhamService
from tests.services.test_doi_ten_dich_vu_db import _dv
from tests.services.test_luot_kham_service_db import KichBan

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _cho_qua(*_a: Any, **_k: Any) -> None:
    return None


def _moi_muc(tc: dict[str, Any]) -> list[dict[str, Any]]:
    return [m for n in tc["chi_dinh_cls"] for m in n["muc"]] + list(tc["thu_thuat"])


async def test_doi_ten_thi_tham_chieu_gui_ten_moi_kem_ten_cu(kb: KichBan) -> None:
    cid = kb.bac_si.clinic_id
    a = f"Siêu âm thử cũ {uuid.uuid4().hex[:6]}"
    pid = await _dv(kb.pool, cid, a)
    ma = await kb.pool.fetchval(
        "SELECT service_code FROM service_price WHERE id = $1::uuid", pid
    )
    svc = PhieuKhamService(kb.pool, kiem_quyen=_cho_qua)

    truoc = [
        m
        for m in _moi_muc(await svc.tham_chieu_that(identity=kb.bac_si))
        if m.get("service_code") == ma
    ]
    assert truoc and all(m["ten_cu"] is None for m in truoc), (
        "chưa đổi tên → ten_cu rỗng"
    )

    await PriceListService(kb.pool).update(
        price_id=pid, identity=kb.bac_si, ten={"name": a + " mới"}
    )
    sau = [
        m
        for m in _moi_muc(await svc.tham_chieu_that(identity=kb.bac_si))
        if m.get("service_code") == ma
    ]
    assert sau, "dịch vụ đã đổi tên vẫn có trong danh mục chỉ định"
    for m in sau:
        assert m["ten_dich_vu"] == a + " mới"
        assert m["ten_cu"] == a


async def test_moi_muc_co_ma_deu_co_khoa_ten_cu(kb: KichBan) -> None:
    """Mục phiếu giấy, ngăn danh mục phòng khám, thủ thuật (kể cả điều trị):
    đều có khoá `ten_cu` — màn không phải đoán mục nào thiếu."""
    tc = await PhieuKhamService(kb.pool, kiem_quyen=_cho_qua).tham_chieu_that(
        identity=kb.bac_si
    )
    muc = _moi_muc(tc)
    assert muc
    thieu = [m.get("nhan") for m in muc if "ten_cu" not in m]
    assert not thieu, f"thiếu ten_cu: {thieu[:5]}"


async def test_muc_phieu_giay_va_thu_thuat_mang_ten_cu(kb: KichBan) -> None:
    """Mục có trên PHIẾU GIẤY (mục C) và THỦ THUẬT gắn mã qua bảng ghép — đường
    khác ngăn "danh mục phòng khám"; cũng phải mang `ten_cu`."""
    cid = kb.bac_si.clinic_id
    svc = PhieuKhamService(kb.pool, kiem_quyen=_cho_qua)
    tc = await svc.tham_chieu_that(identity=kb.bac_si)
    giay = next(
        m["service_code"]
        for n in tc["chi_dinh_cls"]
        if not n["nhom"].endswith("(danh mục phòng khám)")
        for m in n["muc"]
        if m.get("service_code")
    )
    tt = next(t["service_code"] for t in tc["thu_thuat"] if t.get("service_code"))
    await kb.pool.execute(
        "UPDATE service_price SET ten_cu = 'Tên thử cũ ' || service_code"
        " WHERE clinic_id = $1::uuid AND service_code = ANY($2::text[])",
        cid,
        [giay, tt],
    )
    tc = await svc.tham_chieu_that(identity=kb.bac_si)
    for ma in (giay, tt):
        co = [m for m in _moi_muc(tc) if m.get("service_code") == ma]
        assert co and all(m["ten_cu"] == f"Tên thử cũ {ma}" for m in co), ma
