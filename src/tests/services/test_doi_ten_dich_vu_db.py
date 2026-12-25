"""Đổi tên dịch vụ, giữ tên cũ + mô tả (Tuyền 18/12/2026).

Mã dịch vụ là khoá; tên là nhãn. Đổi tên → tên trước dồn vào `ten_cu`. Những chỗ
còn nhận ra dịch vụ qua TÊN ĐÃ CHỤP (dòng khám gộp cũ, đồng bộ danh mục từ tệp)
phải so cả tên cũ — nếu không đổi tên xong là thu tiền khám hai lần hoặc sinh
dòng trùng.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError, ValidationError
from clinicai.services.config_service import PriceListService
from clinicai.services.danh_muc_dich_vu_service import DanhMucDichVuService
from clinicai.services.dich_vu_ten import (
    cac_khoa_ten,
    khoa_ten_chup,
    tach_ten_cu,
    ten_cu_sau_doi,
    ten_dong_chi_dinh,
)
from clinicai.services.phi_kham_service import PhiKhamService
from tests.services.test_luot_kham_service_db import KichBan
from tests.services.test_phi_kham_chon_db import _dich_vu_kham

pytest_plugins = ["tests.services.test_luot_kham_service_db"]


# ── Hàm thuần ───────────────────────────────────────────────────────────────
def test_tach_ten_cu_bo_rong_bo_trung() -> None:
    assert tach_ten_cu(" A ;b\n a ;; B  c ") == ["A", "b", "B c"]
    assert tach_ten_cu(None) == []


def test_ten_cu_sau_doi_them_truoc_rut_moi() -> None:
    assert ten_cu_sau_doi("A", "B", None) == "A"
    assert ten_cu_sau_doi("B", "C", "A") == "A; B"
    # Đổi về một tên cũ: nó thôi là tên cũ.
    assert ten_cu_sau_doi("C", "A", "A; B") == "B; C"
    # Chỉ khác hoa thường / khoảng trắng: không thêm.
    assert ten_cu_sau_doi("Siêu  âm", "siêu âm", None) is None


def test_ten_cu_qua_dai_bi_422() -> None:
    with pytest.raises(ValidationError):
        ten_cu_sau_doi("x" * 300, "y", "z" * 300)


def test_cac_khoa_ten_gom_ten_hien_tai_va_ten_cu() -> None:
    assert cac_khoa_ten("Khám B", "Khám A; Khám Z") == {"khám b", "khám a", "khám z"}
    assert cac_khoa_ten(None, None) == set()


def test_ten_chup_bo_link_nhu_luc_chup() -> None:
    """Phiếu chụp tên đã bỏ link (`clean_name`); tên cũ lưu nguyên chữ có link."""
    cu = "Khám A (https://zalo.me/abc)"
    assert khoa_ten_chup("Khám  A") in cac_khoa_ten("Khám A mới", cu)


@pytest.mark.parametrize(
    ("chup", "hien_hanh", "mong"),
    [
        # Đổi tên sau khi chỉ định: tên mới, kèm tên lúc chỉ định.
        ("Gắn DCTC", "Đặt DCTC", ("Đặt DCTC", "Gắn DCTC")),
        # Không đổi / chỉ khác hoa thường, khoảng trắng: không kèm gì.
        ("Hút BTC", "Hút BTC", ("Hút BTC", None)),
        ("hút  BTC", "Hút BTC", ("Hút BTC", None)),
        # Tên chụp còn dính link như lúc chụp: coi là cùng tên.
        ("Khám A", "Khám A (https://zalo.me/a)", ("Khám A (https://zalo.me/a)", None)),
        # Dịch vụ đã xoá khỏi bảng giá: giữ tên chụp.
        ("Siêu âm cũ", None, ("Siêu âm cũ", None)),
        ("Siêu âm cũ", "  ", ("Siêu âm cũ", None)),
        # Dòng cũ không chụp tên: dùng tên hiện hành.
        (None, "Siêu âm", ("Siêu âm", None)),
        (None, None, ("", None)),
    ],
)
def test_ten_dong_chi_dinh(
    chup: str | None, hien_hanh: str | None, mong: tuple[str, str | None]
) -> None:
    assert ten_dong_chi_dinh(chup, hien_hanh) == mong


@pytest.mark.parametrize(
    "ten_cu",
    ["Khám A", "Khám A (https://zalo.me/abc)", "khám  a; Khám Z"],
)
def test_kham_gop_cu_van_nhan_ra_sau_doi_ten(ten_cu: str) -> None:
    """Dòng gộp cũ chụp "Khám A"; dịch vụ nay tên "Khám A mới" → vẫn là đã thu
    (kể cả tên cũ còn dính link, khác hoa thường / khoảng trắng)."""
    from clinicai.services.bill_service import (
        _nguon_con_duoc_legacy_phu,
        dong_kham_theo_chon,
    )

    kham = dong_kham_theo_chon(
        {"st_id": "x", "name": "Phụ khoa", "khong_hen": False},
        [
            {
                "id": "a",
                "name": "Khám A mới",
                "ten_cu": ten_cu,
                "unit_price": Decimal(100000),
                "billing_owner": "CLINIC",
            }
        ],
    )
    assert kham is not None
    assert _nguon_con_duoc_legacy_phu(
        kham, [{"name_snapshot": "Khám A", "line_total": Decimal(100000)}]
    ) == {"selected-a"}


# ── Database ────────────────────────────────────────────────────────────────


async def _dv(pool: asyncpg.Pool, cid: str, ten: str, group: str = "dich_vu") -> str:
    return str(
        await pool.fetchval(
            'INSERT INTO service_price (clinic_id, service_code, name, "group",'
            " unit_price) VALUES ($1::uuid, $2, $3, $4, 100000) RETURNING id",
            cid,
            f"T_{uuid.uuid4().hex[:10]}",
            ten,
            group,
        )
    )


async def _doc(pool: asyncpg.Pool, pid: str) -> asyncpg.Record:
    r = await pool.fetchrow(
        "SELECT name, ten_cu, mo_ta FROM service_price WHERE id = $1::uuid", pid
    )
    assert r is not None
    return r


@pytest.mark.db
@pytest.mark.asyncio
async def test_doi_ten_ba_lan_giu_ten_cu_va_ghi_su_kien(kb: KichBan) -> None:
    ql, cid = kb.bac_si, kb.bac_si.clinic_id
    svc = PriceListService(kb.pool)
    a = f"Siêu âm thử {uuid.uuid4().hex[:6]}"
    pid = await _dv(kb.pool, cid, a)
    await svc.update(price_id=pid, identity=ql, ten={"name": a + " B"})
    assert tuple(await _doc(kb.pool, pid)) == (a + " B", a, None)
    await svc.update(price_id=pid, identity=ql, ten={"name": a + " C"})
    assert (await _doc(kb.pool, pid))["ten_cu"] == f"{a}; {a} B"
    await svc.update(price_id=pid, identity=ql, ten={"name": a})
    assert tuple(await _doc(kb.pool, pid))[:2] == (a, f"{a} B; {a} C")
    # Chỉ đổi hoa thường: tên đổi, tên cũ giữ, không sự kiện.
    await svc.update(price_id=pid, identity=ql, ten={"name": a.upper()})
    assert tuple(await _doc(kb.pool, pid))[:2] == (a.upper(), f"{a} B; {a} C")
    su_kien = await kb.pool.fetch(
        "SELECT payload FROM event_log WHERE event_type = 'price.service_renamed'"
        " AND aggregate_id = $1",
        pid,
    )
    assert len(su_kien) == 3


@pytest.mark.db
@pytest.mark.asyncio
async def test_doi_ten_trung_dich_vu_khac_bi_409(kb: KichBan) -> None:
    cid = kb.bac_si.clinic_id
    ten = f"Dịch vụ đã có {uuid.uuid4().hex[:6]}"
    await _dv(kb.pool, cid, ten)
    pid = await _dv(kb.pool, cid, ten + " khác")
    with pytest.raises(ConflictError, match="Đã có dịch vụ"):
        await PriceListService(kb.pool).update(
            price_id=pid, identity=kb.bac_si, ten={"name": "  " + ten.lower()}
        )
    assert (await _doc(kb.pool, pid))["name"] == ten + " khác"


@pytest.mark.db
@pytest.mark.asyncio
async def test_doi_nguoc_ve_ten_cu_duoc_du_du_lieu_cu_da_trung(kb: KichBan) -> None:
    """Dữ liệu cũ có sẵn hai dòng cùng tên (khác mã). Đổi một dòng sang tên mới
    rồi đổi NGƯỢC về tên cũ = hoàn tác — không được chặn vì dòng kia."""
    cid = kb.bac_si.clinic_id
    svc = PriceListService(kb.pool)
    ten = f"Trùng sẵn {uuid.uuid4().hex[:6]}"
    await _dv(kb.pool, cid, ten)
    pid = await _dv(kb.pool, cid, ten)
    await svc.update(price_id=pid, identity=kb.bac_si, ten={"name": ten + " mới"})
    await svc.update(price_id=pid, identity=kb.bac_si, ten={"name": ten})
    assert tuple(await _doc(kb.pool, pid))[:2] == (ten, ten + " mới")


@pytest.mark.db
@pytest.mark.asyncio
async def test_patch_khong_con_gi_de_ghi_thi_khong_loi(kb: KichBan) -> None:
    """Gửi lại đúng tên đang có, hoặc `name: null` một mình (JS cũ) → không đổi
    gì, không 500 (UPDATE rỗng), không sự kiện."""
    cid = kb.bac_si.clinic_id
    svc = PriceListService(kb.pool)
    ten = f"Không đổi {uuid.uuid4().hex[:6]}"
    pid = await _dv(kb.pool, cid, ten)
    await svc.update(price_id=pid, identity=kb.bac_si, ten={"name": ten})
    await svc.update(price_id=pid, identity=kb.bac_si, ten={"name": None})
    assert tuple(await _doc(kb.pool, pid)) == (ten, None, None)
    assert not await kb.pool.fetchval(
        "SELECT count(*) FROM event_log WHERE aggregate_id = $1", pid
    )


@pytest.mark.db
@pytest.mark.asyncio
async def test_khong_doi_ten_thuoc_va_khong_de_trong(kb: KichBan) -> None:
    cid = kb.bac_si.clinic_id
    svc = PriceListService(kb.pool)
    thuoc = await _dv(kb.pool, cid, f"Thuốc thử {uuid.uuid4().hex[:6]}", "thuoc")
    with pytest.raises(ValidationError, match="Kho thuốc"):
        await svc.update(price_id=thuoc, identity=kb.bac_si, ten={"name": "Khác"})
    dv = await _dv(kb.pool, cid, f"Dịch vụ thử {uuid.uuid4().hex[:6]}")
    with pytest.raises(ValidationError, match="không được để trống"):
        await svc.update(price_id=dv, identity=kb.bac_si, ten={"name": "   "})


@pytest.mark.db
@pytest.mark.asyncio
async def test_sua_tay_ten_cu_va_mo_ta_co_trong_danh_muc(kb: KichBan) -> None:
    cid = kb.bac_si.clinic_id
    svc = PriceListService(kb.pool)
    pid = await _dv(kb.pool, cid, f"Dịch vụ mô tả {uuid.uuid4().hex[:6]}")
    await svc.update(
        price_id=pid,
        identity=kb.bac_si,
        ten={"ten_cu": " X ;x\n Y ", "mo_ta": "  Làm buổi sáng  "},
    )
    assert tuple(await _doc(kb.pool, pid))[1:] == ("X; Y", "Làm buổi sáng")
    # Màn Bảng giá đọc qua DanhMucDichVuService (nối service_price theo id).
    goi = await DanhMucDichVuService(kb.pool).doc(identity=kb.bac_si)
    dong = next(d for d in goi["dich_vu"] if d["id"] == pid)
    assert (dong["ten_cu"], dong["mo_ta"]) == ("X; Y", "Làm buổi sáng")
    await svc.update(price_id=pid, identity=kb.bac_si, ten={"ten_cu": "", "mo_ta": ""})
    assert tuple(await _doc(kb.pool, pid))[1:] == (None, None)
    with pytest.raises(ValidationError, match="Mô tả"):
        await svc.update(price_id=pid, identity=kb.bac_si, ten={"mo_ta": "a" * 2001})


@pytest.mark.db
@pytest.mark.asyncio
async def test_dong_bo_danh_muc_khong_mat_ten_moi_khong_sinh_dong_trung(
    kb: KichBan,
) -> None:
    cid = kb.bac_si.clinic_id
    cu = f"Thủ thuật tên cũ {uuid.uuid4().hex[:6]}"
    pid = await _dv(kb.pool, cid, cu)
    await PriceListService(kb.pool).update(
        price_id=pid, identity=kb.bac_si, ten={"name": cu + " (tên mới)"}
    )
    nguon = f"thu_{uuid.uuid4().hex[:8]}"
    await kb.pool.execute(
        "INSERT INTO danh_muc_dich_vu_nguon (nguon, thu_tu, nhom, ten, gia)"
        " VALUES ($1, 1, 'Thủ thuật', $2, 150000)",
        nguon,
        cu,
    )
    await kb.pool.fetch("SELECT * FROM public.dong_bo_danh_muc_dich_vu($1)", nguon)
    dong = await kb.pool.fetch(
        "SELECT id::text, name, unit_price FROM service_price"
        " WHERE clinic_id = $1::uuid AND public.khoa_ten_dich_vu(name) IN"
        " (public.khoa_ten_dich_vu($2), public.khoa_ten_dich_vu($2 || ' (tên mới)'))",
        cid,
        cu,
    )
    assert [(r["id"], r["name"]) for r in dong] == [(pid, cu + " (tên mới)")]
    assert dong[0]["unit_price"] == 150000  # vẫn nhận giá từ tệp phòng khám


@pytest.mark.db
@pytest.mark.asyncio
async def test_doi_ten_dich_vu_kham_van_chan_bo_trong_phieu_gop_cu(kb: KichBan) -> None:
    ten = f"Khám thử gộp {uuid.uuid4().hex[:6]}"
    a = await _dich_vu_kham(kb, ten, 100000)
    svc = PhiKhamService(kb.pool)
    await svc.chon(visit_id=kb.visit_id, ids=[a], identity=kb.bac_si)
    cid = kb.bac_si.clinic_id
    cycle = str(uuid.uuid4())
    await kb.pool.execute(
        "INSERT INTO payment_cycle (payment_cycle_id, clinic_id, visit_id, kind,"
        " amount, status, legacy, paid_at, created_at, created_by, confirmed_by,"
        " method) VALUES ($1::uuid, $2::uuid, $3::uuid, 'dich_vu', 100000, 'PAID',"
        " true, now(), now(), $4::uuid, $4::uuid, 'CASH')",
        cycle,
        cid,
        kb.visit_id,
        kb.bac_si.staff_id,
    )
    await kb.pool.execute(
        "INSERT INTO payment_bill_line (clinic_id, payment_cycle_id, visit_id, kind,"
        " source_type, source_id, name_snapshot, quantity, unit, unit_price,"
        " line_total, billing_owner) VALUES ($1::uuid, $2::uuid, $3::uuid,"
        " 'dich_vu', 'exam', $4, $5, 1, 'Lần', 100000, 100000, 'CLINIC')",
        cid,
        cycle,
        kb.visit_id,
        f"exam-{kb.visit_id}",
        ten,
    )
    await PriceListService(kb.pool).update(
        price_id=a, identity=kb.bac_si, ten={"name": ten + " (tên mới)"}
    )
    with pytest.raises(ValidationError, match="phiếu gộp cũ"):
        await svc.chon(visit_id=kb.visit_id, ids=[], identity=kb.bac_si)


@pytest.mark.db
@pytest.mark.asyncio
async def test_chi_dinh_roi_doi_ten_ba_man_hien_ten_moi_kem_truoc_day(
    kb: KichBan,
) -> None:
    """Đổi tên GIỮA NGÀY khi đã có chỉ định (bấm staging 18/12): quầy thu, thẻ
    chỉ định bàn khám, Điều phối ca hiện tên MỚI + "trước đây: tên lúc chỉ
    định"; dịch vụ không đổi tên thì không kèm gì; tên chụp giữ nguyên."""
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
    await kb.pool.execute(  # trả bảng giá như cũ: tệp chạy sau dùng chung DB này
        "DELETE FROM service_price WHERE \"group\" = 'vat_tu' AND service_code = $1",
        kb.ma_sa,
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
