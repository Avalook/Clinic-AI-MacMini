"""Đổi tên dịch vụ GIỮA NGÀY khi đã có chỉ định (bấm staging 18/12/2026).

Tách khỏi `test_doi_ten_dich_vu_db.py`: bài này đổi tên một dịch vụ CHUẨN của danh
mục nên phải trả lại sau khi chạy.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
import pytest_asyncio

from clinicai.services.config_service import PriceListService
from tests.services.test_luot_kham_service_db import KichBan

pytest_plugins = ["tests.services.test_luot_kham_service_db"]


@pytest_asyncio.fixture
async def tra_lai_dich_vu_chuan(kb: KichBan) -> AsyncIterator[None]:
    """Đổi tên một dịch vụ chuẩn xong thì trả lại, không thì bài so danh mục với file
    chuẩn chạy sau trong cùng DB sẽ đỏ giả."""
    cid = kb.bac_si.clinic_id
    goc = await kb.pool.fetchrow(
        "SELECT id, name, ten_cu FROM service_price"
        " WHERE clinic_id = $1::uuid AND service_code = $2",
        cid,
        kb.ma_sa,
    )
    assert goc is not None
    yield
    await kb.pool.execute(
        "DELETE FROM service_price WHERE clinic_id = $1::uuid"
        " AND service_code = $2 AND name = 'Tên dòng nhóm khác'",
        cid,
        kb.ma_sa,
    )
    await kb.pool.execute(
        "UPDATE service_price SET name = $2, ten_cu = $3 WHERE id = $1",
        goc["id"],
        goc["name"],
        goc["ten_cu"],
    )


@pytest.mark.db
@pytest.mark.asyncio
@pytest.mark.usefixtures("tra_lai_dich_vu_chuan")
async def test_chi_dinh_roi_doi_ten_ba_man_hien_ten_moi_kem_truoc_day(
    kb: KichBan,
) -> None:
    """Quầy thu, thẻ chỉ định bàn khám, Điều phối ca hiện tên MỚI + "trước đây: tên
    lúc chỉ định"; dịch vụ không đổi tên thì không kèm gì; tên chụp giữ nguyên."""
    from clinicai.phieu_kham.ket_qua_chi_dinh import doc_ket_qua_theo_chi_dinh
    from clinicai.services.dispatch_service import DispatchService
    from clinicai.services.service_selection_service import cho_khach_quyet
    from tests.services.test_luot_kham_service_db import _vao_kham

    cid = kb.bac_si.clinic_id
    phien = await _vao_kham(kb)
    goc = await kb.pool.fetchrow(
        "SELECT id::text, name FROM service_price"
        " WHERE clinic_id = $1::uuid AND service_code = $2",
        cid,
        kb.ma_sa,
    )
    assert goc is not None
    await kb.svc.authorize_orders(
        consultation_id=phien,
        service_codes=[kb.ma_sa, kb.ma_mau],
        draft_order_ids=None,
        identity=kb.bac_si,
    )
    moi = goc["name"] + " (tên mới)"
    await PriceListService(kb.pool).update(
        price_id=goc["id"], identity=kb.bac_si, ten={"name": moi}
    )
    # Chỉ mục duy nhất là (clinic_id, group, service_code): cùng mã có thể có
    # dòng nhóm khác — tên hiện hành vẫn phải là dòng dịch vụ, ở cả ba màn.
    await kb.pool.execute(
        "INSERT INTO service_price SELECT (jsonb_populate_record("
        " NULL::service_price, to_jsonb(s) || jsonb_build_object('id',"
        " gen_random_uuid(), 'group', 'vat_tu', 'name', 'Tên dòng nhóm khác',"
        " 'ma_kiotviet', NULL, 'ten_cu', NULL))).* FROM service_price s"
        " WHERE s.id = $1::uuid",
        goc["id"],
    )

    async with kb.pool.acquire() as conn:
        quay = (await cho_khach_quyet(conn, cid, [kb.visit_id]))[kb.visit_id]
        ban_kham = await doc_ket_qua_theo_chi_dinh(
            conn, clinic_id=cid, visit_id=kb.visit_id
        )
    dieu_phoi = await DispatchService(kb.pool).chi_dinh(
        clinic_id=cid, visit_id=kb.visit_id
    )
    ma_cua = {
        str(r["id"]): r["service_code"]
        for r in await kb.pool.fetch(
            "SELECT id, service_code FROM service_order WHERE visit_id = $1::uuid",
            kb.visit_id,
        )
    }
    ten_sa_cu = str(goc["name"])
    q = {ma_cua[c["id"]]: (c["ten"], c["ten_truoc_day"]) for c in quay["chi_dinh"]}
    assert q[kb.ma_sa] == (moi, ten_sa_cu)
    assert q[kb.ma_mau][1] is None
    b = {
        d["service_code"]: (d["ten_hien_hanh"], d["ten_truoc_day"], d["ten_hien_thi"])
        for d in ban_kham
    }
    # `ten_hien_thi` = tên chụp (phiếu in dùng) — không đổi nghĩa.
    assert b[kb.ma_sa] == (moi, ten_sa_cu, ten_sa_cu)
    assert b[kb.ma_mau][1] is None
    d = {x["service_code"]: (x["service_name"], x["ten_truoc_day"]) for x in dieu_phoi}
    assert d[kb.ma_sa] == (moi, ten_sa_cu)
    assert d[kb.ma_mau][1] is None
    # Không sửa quá khứ: tên chụp trên chỉ định giữ nguyên.
    assert (
        await kb.pool.fetchval(
            "SELECT service_name FROM service_order"
            " WHERE visit_id = $1::uuid AND service_code = $2",
            kb.visit_id,
            kb.ma_sa,
        )
        == ten_sa_cu
    )
