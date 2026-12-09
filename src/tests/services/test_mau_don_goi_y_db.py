"""Mẫu đơn gợi ý ở màn kê đơn (Tuyền 09/12/2026): đơn gần nhất của khách + ba
đơn (bộ thuốc) hay dùng nhất của phòng khám trong 90 ngày.

Kiểm: lượt đang mở không tự gợi ý chính nó; bộ thuốc đếm theo lượt, không theo
dòng; thuốc chưa có lô ở cơ sở của lượt bị bỏ khỏi mẫu (báo `so_dong_bo`); đơn quầy
bán lẻ (`QUAY`) không tính; khách mới không có mẫu "gần nhất".
"""

from __future__ import annotations

import uuid
from typing import Any

import asyncpg
import pytest

from clinicai.api.identity import StaffIdentity
from clinicai.services.thuoc.mau_don_goi_y import dung_mau, mau_don_goi_y
from tests.lo_thu import thuoc_ten
from tests.services.test_luot_kham_service_db import CLINIC
from tests.services.test_phieu_kham_db import (
    _luot,
    _nguoi,
    pool,  # noqa: F401
)


async def _cho_qua(conn: Any, identity: StaffIdentity, hanh_dong: str) -> None:
    return None


async def _luot_cung_khach(
    conn: asyncpg.Connection, pid: str, loc: str, *, ngay_truoc: int = 0
) -> str:
    return str(
        await conn.fetchval(
            "INSERT INTO visit (clinic_id, clinic_patient_id, status, checked_in_at,"
            " location_id) VALUES ($1::uuid, $2::uuid, 'IN_PROGRESS',"
            " now() - make_interval(days => $4::int), $3::uuid)"
            " RETURNING visit_id::text",
            CLINIC,
            pid,
            loc,
            ngay_truoc,
        )
    )


async def _ke(
    conn: asyncpg.Connection,
    visit: str,
    thuoc: str,
    *,
    sl: str = "1 hộp",
    nguon: str = "BAC_SI",
    luu_y: str | None = None,
) -> None:
    dong = await conn.fetchval(
        "INSERT INTO prescription (clinic_id, source_ref, visit_id, clinic_patient_id,"
        " drug_name_raw, quantity, dosage_instructions, caution, drug_catalog_id,"
        " nguon, drug_mapped_by, drug_mapped_at)"
        " SELECT $1::uuid, $2, v.visit_id, v.clinic_patient_id,"
        "        (SELECT name_raw FROM drug_catalog WHERE id = $4::uuid), $5,"
        "        'Uống — Ngày 1 lần', $7, $4::uuid, $6,"
        "        (SELECT id FROM staff ORDER BY id LIMIT 1), now()"
        "   FROM visit v WHERE v.visit_id = $3::uuid RETURNING id",
        CLINIC,
        f"test-mau-{uuid.uuid4().hex}",
        visit,
        thuoc,
        sl,
        nguon,
        luu_y,
    )
    assert dong is not None


async def _khach_moi(conn: asyncpg.Connection, loc: str) -> str:
    return str(
        await conn.fetchval(
            "INSERT INTO patient (clinic_id, patient_code, full_name, location_id,"
            " birth_year) VALUES ($1::uuid, $2, 'BN mẫu đơn', $3::uuid, 1990)"
            " RETURNING clinic_patient_id::text",
            CLINIC,
            f"MD-{uuid.uuid4().hex[:10]}",
            loc,
        )
    )


@pytest.mark.db
async def test_bon_mau_gan_nhat_va_pho_bien(pool: asyncpg.Pool) -> None:  # noqa: F811
    hau = uuid.uuid4().hex[:6]
    async with pool.acquire() as conn:
        bs = await _nguoi(conn, "DOCTOR")  # nhập lô cần có nhân viên trước
    a = await thuoc_ten(pool, f"MD-A-{hau}")
    b = await thuoc_ten(pool, f"MD-B-{hau}")
    c = await thuoc_ten(pool, f"MD-C-{hau}")
    chua_lo = await thuoc_ten(pool, f"MD-chua-lo-{hau}", ton=0)
    async with pool.acquire() as conn:
        loc = str(bs.location_id)
        luot = await _luot(conn, bs)
        await conn.execute(
            "UPDATE visit SET location_id = $2::uuid WHERE visit_id = $1::uuid",
            luot["visit"],
            loc,
        )
        # Đơn cũ của CHÍNH khách (3 ngày trước): A + thuốc chưa có lô (bỏ khỏi mẫu).
        cu = await _luot_cung_khach(conn, luot["patient"], loc, ngay_truoc=3)
        await _ke(conn, cu, a, sl="3 hộp", luu_y="Lưu ý riêng của khách")
        await _ke(conn, cu, chua_lo)
        # Lượt cũ HƠN NỮA (10 ngày) có bộ khác — không được thắng lượt 3 ngày.
        rat_cu = await _luot_cung_khach(conn, luot["patient"], loc, ngay_truoc=10)
        await _ke(conn, rat_cu, b)
        # Lượt đang mở đã có dòng — không được tự gợi ý chính nó.
        await _ke(conn, luot["visit"], c)
        # Bộ {A, B} kê ở 5 lượt khách khác; lần gần nhất 7 hộp A.
        for i in range(5):
            v = await _luot_cung_khach(conn, await _khach_moi(conn, loc), loc)
            await _ke(conn, v, a, sl=f"{i + 3} hộp", luu_y="Chuyện riêng khách khác")
            await _ke(conn, v, b)
        # Bộ {C} 3 lượt — nhưng 1 lượt là đơn quầy bán lẻ, không tính.
        for nguon in ("BAC_SI", "BAC_SI", "QUAY"):
            v = await _luot_cung_khach(conn, await _khach_moi(conn, loc), loc)
            await _ke(conn, v, c, nguon=nguon)
        # Bộ {B, C} 6 lượt nhưng đã quá 90 ngày (tính theo ngày LƯỢT) → không đếm.
        for _ in range(6):
            v = await _luot_cung_khach(
                conn, await _khach_moi(conn, loc), loc, ngay_truoc=100
            )
            await _ke(conn, v, b)
            await _ke(conn, v, c)

    kq = await mau_don_goi_y(
        pool, visit_id=luot["visit"], identity=bs, kiem_quyen=_cho_qua
    )
    mau = {m["ma"]: m for m in kq["mau"]}

    gn = mau["gan_nhat"]
    assert [d["drug_catalog_id"] for d in gn["dong"]] == [a]
    assert gn["dong"][0]["quantity"] == "3 hộp"
    assert gn["dong"][0]["caution"] == "Lưu ý riêng của khách"  # đơn của chính khách
    assert gn["so_dong_bo"] == 1
    assert gn["ngay"]

    pho = [m for m in kq["mau"] if m["loai"] == "pho_bien"]
    theo_bo = {frozenset(d["drug_catalog_id"] for d in m["dong"]): m for m in pho}
    ab = theo_bo[frozenset({a, b})]
    assert ab["so_lan"] == 5
    dong_a = next(d for d in ab["dong"] if d["drug_catalog_id"] == a)
    assert dong_a["quantity"] == "7 hộp"
    assert dong_a["caution"] is None  # không mang chữ tự do của khách khác
    assert theo_bo[frozenset({c})]["so_lan"] == 2
    assert pho.index(ab) < pho.index(theo_bo[frozenset({c})])
    assert frozenset({b, c}) not in theo_bo
    assert len(pho) <= 3


@pytest.mark.db
async def test_luot_gan_nhat_het_thuoc_ke_duoc_thi_lui_ve_luot_truoc(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    hau = uuid.uuid4().hex[:6]
    async with pool.acquire() as conn:
        bs = await _nguoi(conn, "DOCTOR")
    a = await thuoc_ten(pool, f"MD2-A-{hau}")
    chua_lo = await thuoc_ten(pool, f"MD2-chua-lo-{hau}", ton=0)
    async with pool.acquire() as conn:
        loc = str(bs.location_id)
        luot = await _luot(conn, bs)
        await conn.execute(
            "UPDATE visit SET location_id = $2::uuid WHERE visit_id = $1::uuid",
            luot["visit"],
            loc,
        )
        moi = await _luot_cung_khach(conn, luot["patient"], loc, ngay_truoc=2)
        await _ke(conn, moi, chua_lo)  # lượt gần nhất: chỉ thuốc chưa có lô
        cu = await _luot_cung_khach(conn, luot["patient"], loc, ngay_truoc=20)
        await _ke(conn, cu, a, sl="4 hộp")
    kq = await mau_don_goi_y(
        pool, visit_id=luot["visit"], identity=bs, kiem_quyen=_cho_qua
    )
    gn = next(m for m in kq["mau"] if m["loai"] == "gan_nhat")
    assert [(d["drug_catalog_id"], d["quantity"]) for d in gn["dong"]] == [(a, "4 hộp")]


@pytest.mark.db
async def test_khach_moi_khong_co_mau_gan_nhat(pool: asyncpg.Pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        bs = await _nguoi(conn, "DOCTOR")
        luot = await _luot(conn, bs)
    kq = await mau_don_goi_y(
        pool, visit_id=luot["visit"], identity=bs, kiem_quyen=_cho_qua
    )
    assert all(m["loai"] == "pho_bien" for m in kq["mau"])
    assert kq["so_ngay"] == 90


def test_bo_trung_don_gan_nhat_thi_lay_bo_ke_tiep_toi_da_ba() -> None:
    def d(v: str, *ma: str) -> list[dict[str, Any]]:
        return [{"visit_id": v, "drug_catalog_id": m, "cach_dung_ct": None} for m in ma]

    dong = {
        "gn": d("gn", "x", "y"),
        "p1": d("p1", "y", "x"),  # cùng bộ với đơn gần nhất → bỏ
        "p2": d("p2", "z"),
        "p3": d("p3", "x"),
        "p4": d("p4", "y"),
        "p5": d("p5", "z", "x"),
    }
    ra = dung_mau(
        gan_nhat=[{"visit_id": "gn", "ngay": "01/12/2026"}],
        pho_bien=[{"visit_id": f"p{i}", "so_lan": 10 - i} for i in range(1, 6)],
        dong_theo_luot=dong,
        ke_duoc={"x", "y", "z"},
        bang={},
    )
    assert [(m["ma"], m["so_lan"]) for m in ra] == [
        ("pho_bien_1", 8),
        ("pho_bien_2", 7),
        ("pho_bien_3", 6),
        ("gan_nhat", None),
    ]
    assert [m["tieu_de"] for m in ra] == [
        "Phổ biến 1",
        "Phổ biến 2",
        "Phổ biến 3",
        "Đơn gần nhất",
    ]


def test_mau_khong_con_dong_ke_duoc_thi_an() -> None:
    dong = {
        "v1": [{"visit_id": "v1", "drug_catalog_id": "x", "cach_dung_ct": None}],
        "v2": [{"visit_id": "v2", "drug_catalog_id": None, "cach_dung_ct": None}],
    }
    ra = dung_mau(
        gan_nhat=[{"visit_id": "v2", "ngay": "01/12/2026"}],
        pho_bien=[{"visit_id": "v1", "so_lan": 4}],
        dong_theo_luot=dong,
        ke_duoc={"x"},
        bang={},
    )
    assert [m["ma"] for m in ra] == ["pho_bien_1"]
    assert [d["drug_catalog_id"] for d in ra[0]["dong"]] == ["x"]
    assert ra[0]["so_dong_bo"] == 0
    assert (
        dung_mau(gan_nhat=[], pho_bien=[], dong_theo_luot={}, ke_duoc=set(), bang={})
        == []
    )
