"""Đơn thuốc theo liều 1 ngày × số ngày — đi đúng đường màn bàn khám gọi (03/12/2026).

`PhieuKhamService.luu_don_thuoc` → `cach_dung_db.chuan_hoa_don` → `luu_don_chua_ky`:
số lượng do máy chủ tính, ghi vào `quantity` / `quantity_num` / `unit` như cũ (quầy,
bản in, báo cáo đọc các cột này); `lieu_ngay` / `so_ngay` là sự việc bác sĩ khai.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import asyncpg
import pytest

from clinicai.api.exceptions import ValidationError
from clinicai.services.phieu_kham_service import PhieuKhamService, kiem_quyen_core
from tests.services.test_phieu_kham_db import CLINIC, _nguoi, pool  # noqa: F401
from tests.services.test_thuoc_cach_dung_db import _ecanix, _luot, _thuoc

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


def _svc(pool: asyncpg.Pool) -> PhieuKhamService:  # noqa: F811
    return PhieuKhamService(pool, kiem_quyen=kiem_quyen_core)


async def _cot(pool: asyncpg.Pool, visit: str) -> list[dict[str, Any]]:  # noqa: F811
    async with pool.acquire() as conn:
        return [
            dict(r)
            for r in await conn.fetch(
                "SELECT id::text, quantity, quantity_num, unit, lieu_ngay, so_ngay"
                " FROM prescription WHERE visit_id = $1::uuid AND removed_at IS NULL"
                " ORDER BY created_at, id",
                visit,
            )
        ]


async def test_lieu_2_x_10_ngay_ra_20_vien(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Ecanix: gốc viên, hộp = 60 là đơn vị kê mặc định → số lượng theo VIÊN."""
    async with pool.acquire() as conn:
        bs = await _nguoi(conn, "DOCTOR")
        luot = await _luot(conn, bs)
        t = await _ecanix(conn)
        await conn.execute(
            "UPDATE thuoc_quy_doi SET mac_dinh_ke = true"
            " WHERE drug_catalog_id = $1::uuid",
            t,
        )
    dong = {"drug_catalog_id": t, "drug_name": "Ecanix", "quantity": "1 hộp",
            "lieu_ngay": "2", "so_ngay": "10"}  # fmt: skip
    await _svc(pool).luu_don_thuoc(
        visit_id=luot["visit"], dong=[dong], ly_do=None, identity=bs
    )
    [c] = await _cot(pool, luot["visit"])
    assert (c["quantity"], c["quantity_num"], c["unit"]) == ("20 viên", 20, "viên")
    assert (c["lieu_ngay"], c["so_ngay"]) == (Decimal(2), 10)
    [d] = await _svc(pool).doc_don_thuoc(visit_id=luot["visit"], identity=bs)
    assert (d["lieu_ngay"], d["so_ngay"], d["quantity"]) == ("2", 10, "20 viên")

    # Đổi 2 × 10 → 4 × 5: cùng 20 viên mà liều/số ngày vẫn phải được ghi lại.
    sua = {**dong, "id": d["id"], "quantity": "20 viên", "lieu_ngay": 4, "so_ngay": 5}
    await _svc(pool).luu_don_thuoc(
        visit_id=luot["visit"], dong=[sua], ly_do=None, identity=bs
    )
    [c] = await _cot(pool, luot["visit"])
    assert (c["id"], c["quantity"]) == (d["id"], "20 viên")
    assert (c["lieu_ngay"], c["so_ngay"]) == (Decimal(4), 5)

    # Xoá liều → như hôm nay: số lượng nhập tay đi nguyên, hai cột về NULL.
    tay = {**dong, "id": d["id"], "quantity": "7 viên", "lieu_ngay": "", "so_ngay": ""}
    await _svc(pool).luu_don_thuoc(
        visit_id=luot["visit"], dong=[tay], ly_do=None, identity=bs
    )
    [c] = await _cot(pool, luot["visit"])
    assert (c["quantity"], c["lieu_ngay"], c["so_ngay"]) == ("7 viên", None, None)


async def test_dinh_chinh_dong_giu_cho_trong_don(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Tuyền 03/12 "tự load lại khi nhập": sửa dòng nhà thuốc đã đụng = đính chính
    (dòng mới, mã mới) — màn kê đơn vẫn đọc nó ở ĐÚNG chỗ cũ, không nhảy xuống cuối."""
    async with pool.acquire() as conn:
        bs = await _nguoi(conn, "DOCTOR")
        luot = await _luot(conn, bs)
        t = await _ecanix(conn)
    a = {"drug_catalog_id": t, "drug_name": "Ecanix", "quantity": "1 hộp"}
    b = {"drug_catalog_id": t, "drug_name": "Ecanix B", "quantity": "2 hộp"}
    svc = _svc(pool)
    await svc.luu_don_thuoc(
        visit_id=luot["visit"], dong=[a, b], ly_do=None, identity=bs
    )
    # Hai dòng lưu cùng lần → cùng created_at; thứ tự giữa chúng do MÃ quyết. Sửa
    # cả hai lượt, mỗi lượt một dòng, để chắc dòng nào đổi mã cũng không nhảy chỗ.
    dang = await svc.doc_don_thuoc(visit_id=luot["visit"], identity=bs)
    ten = [a if d["quantity"] == "1 hộp" else b for d in dang]  # theo thứ tự màn
    for i in (0, 1):
        await pool.execute(
            "UPDATE prescription SET closed_at = now() WHERE id = $1::uuid",
            dang[i]["id"],
        )
        sua = [
            {**ten[j], "id": d["id"],
             "quantity": f"{5 + i} hộp" if j == i else d["quantity"]}
            for j, d in enumerate(dang)
        ]  # fmt: skip
        await svc.luu_don_thuoc(
            visit_id=luot["visit"], dong=sua, ly_do="Sửa sau khi chốt", identity=bs
        )
        sau = await svc.doc_don_thuoc(visit_id=luot["visit"], identity=bs)
        assert sau[i]["id"] != dang[i]["id"], "đính chính: dòng mới, mã mới"
        assert sau[i]["quantity"] == f"{5 + i} hộp", "dòng vừa sửa giữ đúng chỗ"
        assert sau[1 - i]["id"] == dang[1 - i]["id"]
        dang = sau


async def test_nua_vien_lam_tron_len(pool: asyncpg.Pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        bs = await _nguoi(conn, "DOCTOR")
        luot = await _luot(conn, bs)
        t = await _ecanix(conn)
    dong = {"drug_catalog_id": t, "drug_name": "Ecanix", "quantity": "",
            "lieu_ngay": "0,5", "so_ngay": "7"}  # fmt: skip
    await _svc(pool).luu_don_thuoc(
        visit_id=luot["visit"], dong=[dong], ly_do=None, identity=bs
    )
    [c] = await _cot(pool, luot["visit"])
    assert c["quantity"] == "4 viên" and c["lieu_ngay"] == Decimal("0.5")


async def test_quay_chi_ban_hop_so_luong_ra_hop(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Danh mục khai "1 hộp = 15 viên" nhưng quầy không bán viên → làm tròn lên hộp."""
    async with pool.acquire() as conn:
        bs = await _nguoi(conn, "DOCTOR")
        luot = await _luot(conn, bs)
        t = await _thuoc(conn, "Kofio thử", "hộp", 150000)
        await conn.execute(
            "UPDATE drug_catalog SET don_vi_con = 'viên', so_lieu_moi_don_vi_goc = 15"
            " WHERE id = $1::uuid",
            t,
        )
    dong = {"drug_catalog_id": t, "drug_name": "Kofio", "quantity": "",
            "lieu_ngay": "2", "so_ngay": "10"}  # fmt: skip
    await _svc(pool).luu_don_thuoc(
        visit_id=luot["visit"], dong=[dong], ly_do=None, identity=bs
    )
    [c] = await _cot(pool, luot["visit"])
    assert (c["quantity"], c["unit"]) == ("2 hộp", "hộp")


async def test_thuoc_boi_de_trong_lieu_nhap_tay(pool: asyncpg.Pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        bs = await _nguoi(conn, "DOCTOR")
        luot = await _luot(conn, bs)
        t = await _thuoc(conn, "Gel bôi thử", "tuýp", 90000)
    dong = {"drug_catalog_id": t, "drug_name": "Gel", "quantity": "2 tuýp",
            "dosage": "Bôi ngày 2 lần"}  # fmt: skip
    await _svc(pool).luu_don_thuoc(
        visit_id=luot["visit"], dong=[dong], ly_do=None, identity=bs
    )
    [c] = await _cot(pool, luot["visit"])
    assert (c["quantity"], c["lieu_ngay"], c["so_ngay"]) == ("2 tuýp", None, None)


@pytest.mark.parametrize(
    ("lieu", "ngay"),
    [("abc", "10"), ("-2", "10"), ("0", "10"), ("101", "10"), ("2", "0"),
     ("2", "366"), ("2", "mười")],
)  # fmt: skip
async def test_o_rac_422_khong_ghi_gi(
    pool: asyncpg.Pool,  # noqa: F811
    lieu: str,
    ngay: str,
) -> None:
    async with pool.acquire() as conn:
        bs = await _nguoi(conn, "DOCTOR")
        luot = await _luot(conn, bs)
        t = await _ecanix(conn)
    dong = {"drug_catalog_id": t, "drug_name": "Ecanix", "quantity": "5 viên",
            "lieu_ngay": lieu, "so_ngay": ngay}  # fmt: skip
    with pytest.raises(ValidationError) as loi:
        await _svc(pool).luu_don_thuoc(
            visit_id=luot["visit"], dong=[dong], ly_do=None, identity=bs
        )
    assert "“Ecanix”" in loi.value.message
    assert await _cot(pool, luot["visit"]) == []


async def test_db_chan_lieu_khong_duong(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Lối ghi khác (không qua máy chủ) cũng không lưu được liều / số ngày ≤ 0."""
    async with pool.acquire() as conn:
        bs = await _nguoi(conn, "DOCTOR")
        luot = await _luot(conn, bs)
        t = await _ecanix(conn)
    dong = {"drug_catalog_id": t, "drug_name": "Ecanix", "quantity": "5 viên"}
    await _svc(pool).luu_don_thuoc(
        visit_id=luot["visit"], dong=[dong], ly_do=None, identity=bs
    )
    async with pool.acquire() as conn:
        for cot in ("lieu_ngay", "so_ngay"):
            with pytest.raises(asyncpg.CheckViolationError):
                await conn.execute(
                    f"UPDATE prescription SET {cot} = 0 WHERE visit_id = $1::uuid",
                    luot["visit"],
                )
    assert CLINIC
