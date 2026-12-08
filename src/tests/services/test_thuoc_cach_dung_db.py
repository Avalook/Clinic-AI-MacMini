"""PR E (26/11/2026): cách dùng có cấu trúc — lưu bản chụp trên đơn, mặc định danh mục.

Đi đúng đường màn gọi: `PhieuKhamService.luu_don_thuoc` tự chạy `chuan_hoa_don` (câu
do máy sinh). Phần máy suy số ngày / ngày hết (`tinh_don`) đã gỡ 03/12.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import asyncpg
import pytest

from clinicai.api.exceptions import ValidationError
from clinicai.services.phieu_kham_service import PhieuKhamService, kiem_quyen_core
from clinicai.services.thuoc import cach_dung_db
from clinicai.services.thuoc.cach_dung import CachDung
from tests.lo_thu import cap_lo_conn
from tests.services.test_phieu_kham_db import CLINIC, _nguoi, pool  # noqa: F401
from tests.services.test_phieu_kham_db import _luot as _luot_goc

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

HAI_LAN = {"kieu": "ngay", "moi_lan": 1, "so_lan": 2, "thoi_diem": "sau ăn"}
CHU_KY = {"kieu": "chu_ky", "moi_lan": 1, "so_lan": 1, "tu_ngay": 5, "den_ngay": 25}


async def _thuoc(conn: asyncpg.Connection, ten: str, goc: str, gia: int) -> str:
    t = str(
        await conn.fetchval(
            "INSERT INTO drug_catalog (clinic_id, name_raw, name_base, unit_price,"
            " don_vi_ban) VALUES ($1::uuid, $2, $2, $3, $4) RETURNING id::text",
            CLINIC,
            f"{ten} {uuid.uuid4().hex[:6]}",
            gia,
            goc,
        )
    )
    await cap_lo_conn(conn, t)  # 30/11: chỉ kê được thuốc đang có lô
    return t


async def _luot(conn: asyncpg.Connection, bs: Any) -> dict[str, str]:
    """Lượt của phiếu khám, ĐẶT ở cơ sở của bác sĩ (30/11: kê thuốc xét hàng ở
    quầy / kho của cơ sở lượt — lượt không rõ cơ sở thì không kê được thuốc)."""
    luot = await _luot_goc(conn, bs)
    await conn.execute(
        "UPDATE visit SET location_id = $2::uuid WHERE visit_id = $1::uuid",
        luot["visit"],
        bs.location_id,
    )
    return luot


async def _ecanix(conn: asyncpg.Connection) -> str:
    """Gốc viên, hộp = 60 viên (như Ecanix sau khi sửa gốc)."""
    t = await _thuoc(conn, "Ecanix thử E", "viên", 9200)
    await conn.execute(
        "INSERT INTO thuoc_quy_doi (clinic_id, drug_catalog_id, don_vi, he_so, gia,"
        " dang_ban) VALUES ($1::uuid, $2::uuid, 'hộp', 60, 550000, true)",
        CLINIC,
        t,
    )
    return t


async def test_luu_ban_chup_cau_may_sinh(pool: asyncpg.Pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        bs = await _nguoi(conn, "DOCTOR")
        luot = await _luot(conn, bs)
        t = await _ecanix(conn)
        t2 = await _thuoc(conn, "Kem bôi thử E", "tuýp", 50000)

    # Lưu như router: chữ cách dùng do MÁY sinh, bản chụp nằm trên dòng.
    svc = PhieuKhamService(pool, kiem_quyen=kiem_quyen_core)
    gui = {
        "drug_catalog_id": t,
        "drug_name": "x",
        "quantity": "1 hộp",
        "dosage": "Uống — chữ màn gửi không được tin",
        "caution": "",
        "duong_dung": "Uống",
        "cach_dung_ct": HAI_LAN,
    }
    # Dòng không gửi cấu trúc (màn bàn khám / quầy): chữ đi nguyên, cột để NULL.
    cu = {"drug_catalog_id": t2, "drug_name": "y", "quantity": "1", "dosage": "bôi"}
    await svc.luu_don_thuoc(
        visit_id=luot["visit"],
        dong=[gui, cu],
        ly_do=None,
        identity=bs,
    )
    theo = {d["drug_catalog_id"]: d for d in await svc.doc_don_thuoc(
        visit_id=luot["visit"], identity=bs)}  # fmt: skip
    d1, d2 = theo[t], theo[t2]
    assert d1["dosage_instructions"] == "Uống — Ngày 2 lần, mỗi lần 1 viên. Sau ăn."
    assert d1["cach_dung_ct"]["kieu"] == "ngay"
    assert d1["cach_dung_ct"]["so_lan"] == 2
    assert d2["cach_dung_ct"] is None and d2["dosage_instructions"] == "bôi"

    # Đổi số lần → câu + bản chụp cùng đổi (đường sửa hướng dẫn tại chỗ).
    sua = {**gui, "id": d1["id"], "cach_dung_ct": {**HAI_LAN, "so_lan": 3}}
    await svc.luu_don_thuoc(
        visit_id=luot["visit"],
        dong=[sua, {**cu, "id": d2["id"]}],
        ly_do=None,
        identity=bs,
    )
    d1 = next(
        d
        for d in await svc.doc_don_thuoc(visit_id=luot["visit"], identity=bs)
        if d["drug_catalog_id"] == t
    )
    assert d1["dosage_instructions"].startswith("Uống — Ngày 3 lần")
    assert d1["cach_dung_ct"]["so_lan"] == 3


@pytest.mark.parametrize(
    "ct",
    [
        {**HAI_LAN, "moi_lan": None, "khoang_lan": [1, 2]},
        {**HAI_LAN, "so_lan": None, "khoang_so_lan": [1, 2]},
        {**HAI_LAN, "moi_lan": None},
        {**HAI_LAN, "so_lan": None},
        {**HAI_LAN, "don_vi_lieu": " "},
        {**CHU_KY, "tu_ngay": None},
        {**CHU_KY, "den_ngay": None},
        {**CHU_KY, "tu_ngay": 26},
    ],
)
async def test_cach_dung_chua_du_van_luu_giu_chu_bac_si(
    pool: asyncpg.Pool,  # noqa: F811
    ct: dict[str, Any],
) -> None:
    """Tự lưu giữa chừng không được làm hỏng cả đơn; chữ bác sĩ gõ không bị đè."""
    async with pool.acquire() as conn:
        bs = await _nguoi(conn, "DOCTOR")
        luot = await _luot(conn, bs)
        thuoc = await _ecanix(conn)
    svc = PhieuKhamService(pool, kiem_quyen=kiem_quyen_core)
    don = {
        "drug_catalog_id": thuoc,
        "drug_name": "Thử",
        "quantity": "1",
        "dosage": "Chữ cũ",
    }
    await svc.luu_don_thuoc(visit_id=luot["visit"], identity=bs, ly_do=None, dong=[don])
    truoc = await svc.doc_don_thuoc(visit_id=luot["visit"], identity=bs)
    sua = {**don, "id": truoc[0]["id"], "dosage": "Chữ chưa đủ", "cach_dung_ct": ct}
    await svc.luu_don_thuoc(visit_id=luot["visit"], identity=bs, ly_do=None, dong=[sua])
    [sau] = await svc.doc_don_thuoc(visit_id=luot["visit"], identity=bs)
    assert sau["dosage_instructions"] == "Chữ chưa đủ"
    assert sau["cach_dung_ct"] is not None


async def test_luu_khoang_da_chon_tao_cau_du_khong_gui_duong_dung(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    async with pool.acquire() as conn:
        bs = await _nguoi(conn, "DOCTOR")
        luot = await _luot(conn, bs)
        thuoc = await _ecanix(conn)
    svc = PhieuKhamService(pool, kiem_quyen=kiem_quyen_core)
    ct = {**HAI_LAN, "khoang_lan": [1, 2], "khoang_so_lan": [1, 2]}
    await svc.luu_don_thuoc(
        visit_id=luot["visit"],
        identity=bs,
        ly_do=None,
        dong=[
            {
                "drug_catalog_id": thuoc,
                "drug_name": "Thử",
                "quantity": "1",
                "dosage": "Chữ cũ sẽ được thay",
                "cach_dung_ct": ct,
            }
        ],
    )
    [dong] = await svc.doc_don_thuoc(visit_id=luot["visit"], identity=bs)
    assert dong["dosage_instructions"] == "Ngày 2 lần, mỗi lần 1 viên. Sau ăn."
    assert dong["cach_dung_ct"]["khoang_lan"] == ["1", "2"]


async def test_ngoai_danh_muc_co_cau_truc_bi_tu_choi() -> None:
    with pytest.raises(ValidationError):
        cach_dung_db.chuan_hoa_dong(
            {"drug_name": "gõ tay", "cach_dung_ct": HAI_LAN, "duong_dung": "Uống"}
        )
    # "Chỉ chữ" thì thuốc gõ tay vẫn lưu được, chữ giữ nguyên.
    ra = cach_dung_db.chuan_hoa_dong(
        {"drug_name": "gõ tay", "dosage": "bôi", "cach_dung_ct": {"kieu": "chu"}}
    )
    assert ra["dosage"] == "bôi" and ra["cach_dung_ct"]["kieu"] == "chu"


async def test_khai_mac_dinh_o_danh_muc(pool: asyncpg.Pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        ds = await _nguoi(conn, "PHARMACIST")
        t = await _thuoc(conn, "Thuốc hộp thử E", "hộp", 300000)
    truoc = await cach_dung_db.doc_mac_dinh(pool, identity=ds, thuoc_id=t)
    assert truoc["can_khai_so_lieu"] is True

    ct = CachDung.model_validate({**HAI_LAN, "khoang_lan": [1, 2], "moi_lan": None})
    sau = await cach_dung_db.luu_mac_dinh(
        pool, identity=ds, thuoc_id=t, ct=ct, so_lieu=Decimal(30)
    )
    assert sau["so_lieu_moi_don_vi_goc"] == Decimal(30)
    assert sau["cau"] == "Ngày 2 lần, mỗi lần 1–2 viên. Sau ăn."

    async with pool.acquire() as conn:
        mau = await cach_dung_db.gan_mac_dinh_ke_don(
            conn, CLINIC, [{"drug_catalog_id": t}, {"drug_catalog_id": None}]
        )
        nk = await conn.fetchval(
            "SELECT count(*) FROM event_log"
            " WHERE event_type = 'pharmacy.drug_usage_set' AND aggregate_id::text = $1",
            t,
        )
    assert mau[0]["cach_dung_ct"]["khoang_lan"] == ["1", "2"]
    assert mau[1]["cach_dung_ct"] is None
    assert nk == 1, "đổi mặc định phải có nhật ký"
