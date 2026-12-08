"""Ai sửa được KHO / QUẦY thuốc — trên DB thật (Tuyền 08/12/2026).

Mỗi bài dựng một CƠ SỞ RIÊNG (is_active = false) có phòng quầy thuốc riêng, nên lịch
trực thử không lọt sang quầy của bài khác. Giờ "bây giờ" được ghim (10:00 hoặc 03:00
giờ Việt Nam) để bài không phụ thuộc lúc chạy.
"""

from __future__ import annotations

# ruff: noqa: F811 — fixture pool từ test_luot_kham_service_db.
import uuid
from dataclasses import dataclass
from datetime import datetime, time

import asyncpg
import pytest
import pytest_asyncio

from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import CLINIC_TZ, hom_nay_vn
from clinicai.core.exceptions import SafetyGateError
from clinicai.permissions import kho_quay as kq
from clinicai.services.kiem_ke.danh_sach import danh_sach_lan
from tests.services.test_luot_kham_service_db import CLINIC, _nguoi, pool  # noqa: F401
from tests.thu_kho import cap_thu_kho

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@dataclass
class Quay:
    pool: asyncpg.Pool
    loc: str
    phong: str
    ds: StaffIdentity  # dược sĩ, KHÔNG phải thủ kho


def _ghim_gio(monkeypatch: pytest.MonkeyPatch, gio: int) -> None:
    luc = datetime.combine(hom_nay_vn(), time(gio, 0), CLINIC_TZ)
    monkeypatch.setattr(kq, "now_vn", lambda: luc)


@pytest_asyncio.fixture
async def qt(pool: asyncpg.Pool) -> Quay:
    duoi = uuid.uuid4().hex[:8]
    async with pool.acquire() as conn:
        loc = str(
            await conn.fetchval(
                "INSERT INTO clinic_location (clinic_id, code, name, is_active)"
                " VALUES ($1::uuid, $2, 'Quầy quyền thử', false) RETURNING id::text",
                CLINIC,
                f"QK{duoi}",
            )
        )
        phong = str(
            await conn.fetchval(
                "INSERT INTO clinic_room (clinic_id, location_id, code, name,"
                " node_code, is_active, accepting, sort) VALUES ($1::uuid, $2::uuid,"
                " $3, 'Quầy thuốc thử', 'DICHVU-NHATHUOC', true, true, 999)"
                " RETURNING id::text",
                CLINIC,
                loc,
                f"P-QT-{duoi}",
            )
        )
        await conn.execute(
            "INSERT INTO phong_chuc_nang (clinic_id, room_id, work_pack, theo_phong)"
            " VALUES ($1::uuid, $2::uuid, 'truc_quay_thuoc', false)",
            CLINIC,
            phong,
        )
        ds = await _nguoi(conn, loc, "PHARMACIST")
    return Quay(pool, loc, phong, ds)


async def _xep_lich(
    qt: Quay, ai: StaffIdentity, ca: str, *, phong: str | None = None
) -> None:
    ma = f"VT-{uuid.uuid4().hex[:8]}"
    await qt.pool.execute(
        "INSERT INTO vi_tri_lam_viec (clinic_id, code, ten, room_id, nhom_nghe)"
        " VALUES ($1::uuid, $2, $3, $4::uuid, 'DIEU_DUONG')",
        CLINIC,
        ma,
        f"Vị trí {ma}",
        phong or qt.phong,
    )
    await qt.pool.execute(
        "INSERT INTO work_roster (clinic_id, week_start, work_date, shift, station,"
        " staff_id, staff_name, status)"
        " SELECT $1::uuid, d - (extract(isodow from d)::int - 1), d, $2, $3,"
        " $4::uuid, 'Dược sĩ thử', 'APPROVED' FROM (SELECT $5::date AS d) x",
        CLINIC,
        ca,
        ma,
        ai.staff_id,
        hom_nay_vn(),
    )


async def _lo(qt: Quay, noi: str) -> str:
    thuoc = await qt.pool.fetchval(
        "INSERT INTO drug_catalog (clinic_id, name_raw, name_base, don_vi_ban)"
        " VALUES ($1::uuid, $2, $2, 'viên') RETURNING id::text",
        CLINIC,
        f"Thuốc quyền {uuid.uuid4().hex[:8]}",
    )
    return str(
        await qt.pool.fetchval(
            "INSERT INTO drug_batch (clinic_id, drug_catalog_id, batch_code,"
            " expiry_date, unit, location_id, noi_chua) VALUES ($1::uuid,"
            " $2::uuid, $3, '2099-12-31', 'viên', $4::uuid, $5) RETURNING id::text",
            CLINIC,
            thuoc,
            f"LOQ-{uuid.uuid4().hex[:10]}",
            qt.loc,
            noi,
        )
    )


async def _lan_chot(qt: Quay, ca: str) -> str:
    return str(
        await qt.pool.fetchval(
            "INSERT INTO kiem_ke_ca (clinic_id, location_id, ngay, ca, loai,"
            " trang_thai, tao_boi, chot_boi, chot_luc) VALUES ($1::uuid, $2::uuid,"
            " $3, $4, 'DOT_XUAT', 'CHOT', $5::uuid, $5::uuid, now())"
            " RETURNING id::text",
            CLINIC,
            qt.loc,
            hom_nay_vn(),
            ca,
            qt.ds.staff_id,
        )
    )


async def _chan(coro: object) -> str:
    with pytest.raises(SafetyGateError) as e:
        await coro  # type: ignore[misc]
    return str(e.value)


# ── KHO: chỉ Thủ kho ───────────────────────────────────────────────────────────


async def test_duoc_si_khong_sua_duoc_kho(qt: Quay) -> None:
    async with qt.pool.acquire() as c:
        assert "Thủ kho" in await _chan(kq.doi_sua_kho(c, qt.ds))


async def test_duoc_si_duoc_bat_thu_kho_thi_sua_duoc_kho_va_quay(
    qt: Quay, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ghim_gio(monkeypatch, 3)  # ngoài mọi ca: thủ kho vẫn sửa quầy
    await cap_thu_kho(qt.pool, qt.ds)
    async with qt.pool.acquire() as c:
        await kq.doi_sua_kho(c, qt.ds)
        await kq.doi_sua_quay(c, qt.ds)
        q = await kq.quyen_kho_quay(c, qt.ds)
    assert (q.sua_kho, q.sua_quay, q.ca_truc) == (True, True, ())


async def test_quan_ly_moi_tao_la_thu_kho(qt: Quay) -> None:
    async with qt.pool.acquire() as c:
        ql = await _nguoi(c, qt.loc, "MANAGEMENT")
        await kq.doi_sua_kho(c, ql)


async def test_vai_thuong_mo_full_khong_tu_thanh_thu_kho(qt: Quay) -> None:
    # KHOI_MO_FULL mở mọi khối cho mọi vai — trừ khối chỉ quản lý (thu_kho nằm đó).
    async with qt.pool.acquire() as c:
        for vai in ("CASHIER", "RECEPTION", "DOCTOR", "CSKH"):
            ai = await _nguoi(c, qt.loc, vai)
            await _chan(kq.doi_sua_kho(c, ai))


# ── QUẦY: thủ kho, hoặc người trực phòng quầy thuốc trong giờ ca ───────────────


async def test_truc_quay_trong_ca_sua_duoc_quay(
    qt: Quay, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ghim_gio(monkeypatch, 10)
    await _xep_lich(qt, qt.ds, "SANG")
    async with qt.pool.acquire() as c:
        await kq.doi_sua_quay(c, qt.ds)
        q = await kq.quyen_kho_quay(c, qt.ds)
        await _chan(kq.doi_sua_kho(c, qt.ds))  # trực quầy KHÔNG thành thủ kho
    assert (q.sua_kho, q.sua_quay) == (False, True)
    assert q.ca_truc == ((hom_nay_vn(), "SANG"),)


async def test_truc_quay_ngoai_gio_ca_bi_chan(
    qt: Quay, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ghim_gio(monkeypatch, 3)
    await _xep_lich(qt, qt.ds, "SANG")
    async with qt.pool.acquire() as c:
        assert "không trong ca trực" in await _chan(kq.doi_sua_quay(c, qt.ds))
        q = await kq.quyen_kho_quay(c, qt.ds)
    assert (q.sua_kho, q.sua_quay) == (False, False)


async def test_khong_xep_lich_thi_khong_sua_quay(
    qt: Quay, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ghim_gio(monkeypatch, 10)
    async with qt.pool.acquire() as c:
        await _chan(kq.doi_sua_quay(c, qt.ds))


async def test_lich_o_phong_khac_khong_tinh(
    qt: Quay, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ghim_gio(monkeypatch, 10)
    phong_kham = str(
        await qt.pool.fetchval(
            "INSERT INTO clinic_room (clinic_id, location_id, code, name, node_code,"
            " is_active, accepting, sort) VALUES ($1::uuid, $2::uuid, $3,"
            " 'Phòng khám thử', 'KHAM-PHUKHOA', true, true, 999) RETURNING id::text",
            CLINIC,
            qt.loc,
            f"P-K-{uuid.uuid4().hex[:8]}",
        )
    )
    await _xep_lich(qt, qt.ds, "FULL", phong=phong_kham)
    async with qt.pool.acquire() as c:
        await _chan(kq.doi_sua_quay(c, qt.ds))


async def test_lich_bi_tu_choi_khong_tinh(
    qt: Quay, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ghim_gio(monkeypatch, 10)
    await _xep_lich(qt, qt.ds, "SANG")
    await qt.pool.execute(
        "UPDATE work_roster SET status = 'REJECTED' WHERE staff_id = $1::uuid",
        qt.ds.staff_id,
    )
    async with qt.pool.acquire() as c:
        await _chan(kq.doi_sua_quay(c, qt.ds))


# ── Lô: theo nơi chứa của lô ──────────────────────────────────────────────────


async def test_lo_o_quay_theo_luat_quay_lo_o_kho_theo_luat_kho(
    qt: Quay, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ghim_gio(monkeypatch, 10)
    await _xep_lich(qt, qt.ds, "SANG")
    lo_quay, lo_kho = await _lo(qt, "QUAY"), await _lo(qt, "KHO")
    async with qt.pool.acquire() as c:
        await kq.doi_sua_lo(c, qt.ds, lo_id=lo_quay)
        await _chan(kq.doi_sua_lo(c, qt.ds, lo_id=lo_kho))
        # id rác / không thấy lô → luật kho (chặt hơn), không 500.
        await _chan(kq.doi_sua_lo(c, qt.ds, lo_id="rac"))
        await _chan(kq.doi_sua_lo(c, qt.ds, lo_id=str(uuid.uuid4())))


async def test_lo_theo_so_kho_tim_ra_lo(
    qt: Quay, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ghim_gio(monkeypatch, 10)
    await _xep_lich(qt, qt.ds, "SANG")
    lo_quay = await _lo(qt, "QUAY")
    txn = str(
        await qt.pool.fetchval(
            "INSERT INTO inventory_txn (clinic_id, drug_batch_id, txn_type,"
            " quantity, performed_by_staff_id) VALUES ($1::uuid, $2::uuid,"
            " 'RECEIVE', 5, $3::uuid) RETURNING id::text",
            CLINIC,
            lo_quay,
            qt.ds.staff_id,
        )
    )
    async with qt.pool.acquire() as c:
        await kq.doi_sua_lo(c, qt.ds, txn_id=txn)


# ── Lần kiểm kê: nháp ai trực cũng làm tiếp; đã chốt chỉ đúng ca ──────────────


async def test_lan_chot_dung_ca_sua_duoc_khac_ca_bi_chan(
    qt: Quay, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ghim_gio(monkeypatch, 10)
    await _xep_lich(qt, qt.ds, "SANG")
    cung_ca, ca_toi = await _lan_chot(qt, "SANG"), await _lan_chot(qt, "TOI")
    async with qt.pool.acquire() as c:
        await kq.doi_sua_lan_kiem_ke(c, qt.ds, cung_ca)
        cau = await _chan(kq.doi_sua_lan_kiem_ke(c, qt.ds, ca_toi))
    assert "ca Tối" in cau
    # Cờ màn nhận = cùng câu trả lời của cửa ghi.
    ds = await danh_sach_lan(qt.pool, identity=qt.ds)
    co = {r["id"]: r["sua_duoc"] for r in ds}
    assert (co[cung_ca], co[ca_toi]) == (True, False)


async def test_thu_kho_sua_moi_lan_chot(
    qt: Quay, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ghim_gio(monkeypatch, 3)
    lan = await _lan_chot(qt, "TOI")
    await cap_thu_kho(qt.pool, qt.ds)
    async with qt.pool.acquire() as c:
        await kq.doi_sua_lan_kiem_ke(c, qt.ds, lan)


async def test_lan_khong_thay_theo_luat_quay(
    qt: Quay, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ghim_gio(monkeypatch, 10)
    await _xep_lich(qt, qt.ds, "SANG")
    async with qt.pool.acquire() as c:
        await kq.doi_sua_lan_kiem_ke(c, qt.ds, str(uuid.uuid4()))
        await kq.doi_sua_lan_kiem_ke(c, qt.ds, "rac")
