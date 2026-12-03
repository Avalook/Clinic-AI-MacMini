"""Quầy thu thuốc sửa LIỀU × SỐ NGÀY dòng bác sĩ kê (Tuyền 03/12/2026: "bê nguyên màn
đó cho thu ngân, thu ngân có thể sửa được").

Ca: quầy điền liều + ngày → số lượng máy tính, dấu thu ngân, số bác sĩ kê gốc · bác sĩ
lưu lại đơn với cùng liều thì số quầy KHÔNG bị đè (lỗi staging: Dermolivo 3 → 1) ·
quầy gõ thẳng số lượng thì bỏ liều, bác sĩ lưu lại cũng không đè · ô rác 422 không
ghi gì · chỉ điền một ô thì chưa tính · đã thu tiền thì khoá · dòng quầy thêm từ chối.
"""

# ruff: noqa: F811 — fixture `q` được IMPORT từ CP1.

from __future__ import annotations

from typing import Any

import pytest

from clinicai.api.exceptions import ConflictError, ValidationError
from clinicai.services.phieu_kham_service import PhieuKhamService, kiem_quyen_core
from clinicai.services.quay_thuoc_service import QuayThuocService
from clinicai.services.thuoc.lieu_quay import gan_don_vi_lieu, sua_lieu_ngay
from tests.services.test_quay_thuoc_dien_so_luong_db import (
    _don_trong_so_luong,
    _tat_kho_thuoc,  # noqa: F401
)
from tests.services.test_tien_thuoc_cp1_db import Quay, q  # noqa: F401
from tests.services.test_tien_thuoc_cp3_db import _thu

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _dong(q: Quay, rx: str) -> dict[str, Any]:
    ds = (await QuayThuocService(q.pool).doc(visit_id=q.visit_id, identity=q.thu_ngan))[
        "dong"
    ]
    return next(d for d in ds if d["id"] == rx)


async def _dong_co_so(q: Quay, so: str = "4 viên") -> str:
    rx, _ = await _don_trong_so_luong(q)
    await q.pool.execute(
        "UPDATE prescription SET quantity = $2, quantity_num = 4, unit = 'viên'"
        " WHERE id = $1::uuid",
        rx,
        so,
    )
    return rx


async def _sua(q: Quay, rx: str, lieu: Any, ngay: Any) -> dict[str, Any]:
    return await sua_lieu_ngay(
        QuayThuocService(q.pool),
        prescription_id=rx,
        lieu_ngay=lieu,
        so_ngay=ngay,
        identity=q.thu_ngan,
    )


async def _bac_si_luu_lai(q: Quay, rx: str) -> None:
    """Bác sĩ mở bàn khám, đơn tự lưu lại đúng như đang hiện (không gõ gì)."""
    svc = PhieuKhamService(q.pool, kiem_quyen=kiem_quyen_core)
    don = await svc.doc_don_thuoc(visit_id=q.visit_id, identity=q.bac_si)
    dong = [
        {"id": d["id"], "drug_catalog_id": d["drug_catalog_id"],
         "drug_name": d["drug_name_raw"], "quantity": d["quantity"],
         "lieu_ngay": d["lieu_ngay"] or "", "so_ngay": d["so_ngay"] or ""}
        for d in don
    ]  # fmt: skip
    await svc.luu_don_thuoc(
        visit_id=q.visit_id, dong=dong, ly_do="Sửa sau khi thu", identity=q.bac_si
    )
    assert any(x["id"] == rx for x in dong)


async def test_quay_dien_lieu_ngay_ra_so_luong_va_bac_si_luu_lai_khong_de(
    q: Quay,
) -> None:
    rx = await _dong_co_so(q)
    kq = await _sua(q, rx, "2", "5")
    assert kq["so_luong"] == "10 viên"
    d = await _dong(q, rx)
    assert (d["quantity"], d["lieu_ngay"], d["so_ngay"]) == ("10 viên", "2", 5)
    assert d["so_luong_do_thu_ngan"] and d["so_ke_goc"] == "4 viên"
    don = await QuayThuocService(q.pool).doc(visit_id=q.visit_id, identity=q.thu_ngan)
    don = await gan_don_vi_lieu(q.pool, q.thu_ngan.clinic_id, don)
    assert [x["don_vi_lieu"] for x in don["dong"] if x["id"] == rx] == ["viên"]
    [cau] = [x["so_luong_cach_tinh"] for x in don["dong"] if x["id"] == rx]
    assert cau == "2 viên × 5 ngày = 10 viên", "quầy thấy cùng câu với bàn khám"
    await _bac_si_luu_lai(q, rx)
    d = await _dong(q, rx)
    assert (d["quantity"], d["so_luong_do_thu_ngan"]) == ("10 viên", True)


async def test_quay_go_thang_so_luong_bo_lieu_bac_si_luu_lai_khong_de(
    q: Quay,
) -> None:
    rx = await _dong_co_so(q)
    await _sua(q, rx, "2", "5")
    await QuayThuocService(q.pool).doi_so_luong(
        prescription_id=rx, so_luong=3, identity=q.thu_ngan
    )
    d = await _dong(q, rx)
    assert (d["quantity"], d["lieu_ngay"], d["so_ngay"]) == ("3 viên", None, None)
    await _bac_si_luu_lai(q, rx)
    assert (await _dong(q, rx))["quantity"] == "3 viên"


async def test_chi_mot_o_chua_tinh_so_luong(q: Quay) -> None:
    rx = await _dong_co_so(q)
    await _sua(q, rx, "2", "")
    d = await _dong(q, rx)
    assert (d["quantity"], d["lieu_ngay"], d["so_ngay"]) == ("4 viên", "2", None)
    assert d["so_luong_do_thu_ngan"] is False


@pytest.mark.parametrize(("lieu", "ngay"), [("abc", "5"), ("0", "5"), ("2", "mười")])
async def test_o_rac_422_khong_ghi_gi(q: Quay, lieu: str, ngay: str) -> None:
    rx = await _dong_co_so(q)
    with pytest.raises(ValidationError):
        await _sua(q, rx, lieu, ngay)
    d = await _dong(q, rx)
    assert (d["quantity"], d["lieu_ngay"], d["so_ngay"]) == ("4 viên", None, None)


async def test_xoa_trong_ca_hai_o_bo_lieu_giu_so_luong_va_co_su_kien(q: Quay) -> None:
    rx = await _dong_co_so(q)
    await _sua(q, rx, "2", "5")
    await _sua(q, rx, "", "")
    d = await _dong(q, rx)
    assert (d["quantity"], d["lieu_ngay"], d["so_ngay"]) == ("10 viên", None, None)
    hd = await q.pool.fetch(
        "SELECT payload->>'hanh_dong' AS h FROM domain_event"
        " WHERE event_type = 'medicine.counter_changed' AND aggregate_id = $1::uuid",
        q.visit_id,
    )
    assert [r["h"] for r in hd].count("SUA_LIEU_NGAY") == 2


async def test_dong_quay_them_tu_choi(q: Quay) -> None:
    rx = await _dong_co_so(q)
    await q.pool.execute(
        "UPDATE prescription SET nguon = 'QUAY' WHERE id = $1::uuid", rx
    )
    with pytest.raises(ValidationError, match="bác sĩ kê"):
        await _sua(q, rx, "2", "5")


async def test_da_thu_tien_thi_khoa(q: Quay) -> None:
    rx = await _dong_co_so(q)
    await _thu(q)
    with pytest.raises(ConflictError):
        await _sua(q, rx, "2", "5")
