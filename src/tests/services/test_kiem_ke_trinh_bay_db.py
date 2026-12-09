"""Cờ máy chủ cho màn Kiểm kê trình bày lại (Tuyền 09/12/2026).

- ``chep_khac``: số đã đếm lại KHÁC số chép. Trước đây màn tự suy "đã gõ lại = đã sửa"
  nên tô đỏ cả "đã sửa: 11 → 11" (gõ số khác rồi gõ về đúng số chép).
- ``nguon_chep_luc`` / ``nguon_chep_ngay`` ở cửa nhắc: nút "Chép số …" ghi rõ chép từ
  lần nào — cùng nguồn với `chep_lan_gan_nhat` (lần chốt mới nhất, mọi ngày).
"""

from __future__ import annotations

# ruff: noqa: F811 — fixture q / co được import.
from datetime import timedelta
from decimal import Decimal

import pytest

from clinicai.core.clock import hom_nay_vn
from clinicai.services import kiem_ke_ca_service as kk
from clinicai.services.kiem_ke import lan
from clinicai.services.kiem_ke.danh_sach import danh_sach_lan
from tests.services.test_kho_quay_db import Co, co  # noqa: F401
from tests.services.test_kiem_ke_ca_db import _chot, _dem, _thuoc_co_ton
from tests.services.test_kiem_ke_gop_db import _lan, _lan_hom_qua
from tests.services.test_tien_thuoc_cp1_db import q  # noqa: F401

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

D = Decimal


async def test_go_khac_roi_go_ve_dung_so_chep_la_khop_khong_phai_da_sua(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 8)
    b, _ = await _thuoc_co_ton(co, 4)
    c, _ = await _thuoc_co_ton(co, 5)
    await _lan(co, **{a: 8, b: 4, c: 5})
    p = await _lan(co)
    await lan.chep_lan_gan_nhat(co.q.pool, identity=co.ds, phieu_id=p)
    await _dem(co, p, **{a: 6})
    kq = await _dem(co, p, **{a: 8, b: 3})  # a gõ về đúng 8; b đếm ra 3
    theo = {d["drug_catalog_id"]: d for d in kq["dong"]}
    # (số chép, chưa đếm lại, khác số chép)
    assert (theo[a]["chep_goc"], theo[a]["chep_chua_dem"], theo[a]["chep_khac"]) == (
        D(8),
        False,
        False,
    )
    assert (theo[b]["chep_chua_dem"], theo[b]["chep_khac"]) == (False, True)
    assert (theo[c]["chep_chua_dem"], theo[c]["chep_khac"]) == (True, False)


async def test_khong_chep_thi_khong_co_co_khac(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 8)
    p = await _lan(co)
    kq = await _dem(co, p, **{a: 7})
    assert (kq["dong"][0]["chep_goc"], kq["dong"][0]["chep_khac"]) == (None, False)


async def test_chep_bo_lo_da_ve_kho_de_lan_moi_van_luu_duoc(co: Co) -> None:
    """Bấm thật 09/12: lần chốt hôm qua đếm một lô nay đã chuyển về KHO → chép sang
    lần mới → mọi lần lưu sau đều 422 "lô này không phải lô ở quầy"."""
    a, lo = await _thuoc_co_ton(co, 8)
    b, _ = await _thuoc_co_ton(co, 4)
    await kk.luu_dem(
        co.q.pool,
        identity=co.ds,
        phieu_id=(nguon := await _lan(co)),
        dong=[
            {"drug_catalog_id": a, "don_vi": "viên", "drug_batch_id": lo, "dem": 8},
            {"drug_catalog_id": b, "don_vi": "viên", "dem": 4},
        ],
    )
    await _chot(co, nguon)
    await co.q.pool.execute(
        "UPDATE drug_batch SET noi_chua = 'KHO' WHERE id = $1::uuid", lo
    )
    p = await _lan(co)
    kq = await lan.chep_lan_gan_nhat(co.q.pool, identity=co.ds, phieu_id=p)
    lo_chep = [x["drug_batch_id"] for d in kq["dong"] for x in d["lo"]]
    assert lo not in lo_chep
    # Thuốc chỉ có lô đã về kho: bỏ cả dòng (không giữ tổng 8 → hộp chốt báo lệch giả).
    assert a not in {d["drug_catalog_id"] for d in kq["dong"]}
    await _dem(co, p, **{b: 4})  # trước đây: ValidationError (422)


async def test_nhac_noi_nguon_chep_la_lan_chot_moi_nhat_moi_ngay(co: Co) -> None:
    n = await lan.nhac_kiem_ke(co.q.pool, identity=co.ds)
    assert (n["nguon_chep_luc"], n["nguon_chep_ngay"]) == (None, None)
    a, _ = await _thuoc_co_ton(co, 8)
    await _lan_hom_qua(co, **{a: 8})
    n = await lan.nhac_kiem_ke(co.q.pool, identity=co.ds)
    assert n["nguon_chep_ngay"] == hom_nay_vn() - timedelta(days=1)
    assert n["nguon_chep_luc"] is not None
    await _lan(co, **{a: 7})
    await _lan(co)  # lần đang đếm (chưa chốt) không là nguồn chép
    n = await lan.nhac_kiem_ke(co.q.pool, identity=co.ds)
    assert n["nguon_chep_ngay"] == hom_nay_vn()
    # Xem ngày cũ: nguồn chép vẫn là lần mới nhất (chép chỉ làm ở hôm nay).
    cu = await lan.nhac_kiem_ke(
        co.q.pool, identity=co.ds, ngay=(hom_nay_vn() - timedelta(days=3)).isoformat()
    )
    assert cu["nguon_chep_ngay"] == hom_nay_vn()


async def test_lan_dem_do_ngay_truoc_bi_bo_hom_nay_mo_lan_moi(co: Co) -> None:
    """Tuyền 09/12 (bấm staging): hôm qua đếm dở không chốt = hôm qua chưa kiểm kê —
    bỏ lần dở, hôm nay mở lần mới; không bắt quay về hôm qua để chốt."""
    hom_qua = hom_nay_vn() - timedelta(days=1)
    p = await lan.mo_lan(co.q.pool, identity=co.ds, ghi_chu="ca tối")
    drug, _ = await _thuoc_co_ton(co)
    await _dem(co, p["id"], **{drug: 9})
    await co.q.pool.execute(
        "UPDATE kiem_ke_ca SET ngay = $2, tao_luc = now() - interval '1 day'"
        " WHERE id = $1::uuid",
        p["id"],
        hom_qua,
    )
    # Ngày hôm qua không còn hiện lần dở (màn không tự mở nó, không nút "Tiếp tục").
    assert not await danh_sach_lan(co.q.pool, identity=co.ds, ngay=hom_qua)
    moi = await lan.mo_lan(co.q.pool, identity=co.ds)
    assert moi["id"] != p["id"] and moi["ngay"] == hom_nay_vn()
    assert moi["moi_mo"] is True and not moi["dong"] and moi["ghi_chu"] is None
    assert moi["bo_do_ngay"] == hom_qua
    assert not await co.q.pool.fetchval(
        "SELECT count(*) FROM kiem_ke_ca WHERE id = $1::uuid", p["id"]
    )
    so = await co.q.pool.fetchval(  # còn dấu vết trong nhật ký: ngày nào, mấy dòng
        "SELECT payload->>'so_dong' FROM event_log WHERE event_type ="
        " 'pharmacy.kiem_ke_ca_bo_do' AND payload->>'ngay' = $1",
        hom_qua.isoformat(),
    )
    assert so == "1"
    nhac = await lan.nhac_kiem_ke(co.q.pool, identity=co.ds)
    assert nhac["ngay_truoc_chua_kiem"] == hom_qua
    # Mở lại hôm nay: đúng lần vừa mở, không bỏ gì nữa.
    lai = await lan.mo_lan(co.q.pool, identity=co.ds)
    assert lai["id"] == moi["id"] and lai["bo_do_ngay"] is None


async def test_lan_dem_do_hom_nay_khong_bi_bo(co: Co) -> None:
    p = await lan.mo_lan(co.q.pool, identity=co.ds)
    drug, _ = await _thuoc_co_ton(co)
    await _dem(co, p["id"], **{drug: 9})
    lai = await lan.mo_lan(co.q.pool, identity=co.ds)
    assert lai["id"] == p["id"] and len(lai["dong"]) == 1 and lai["bo_do_ngay"] is None
