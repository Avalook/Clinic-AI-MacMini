"""Kê đơn chỉ thuốc trong danh mục; quầy chỉ thêm thuốc đang có hàng; vật tư miễn;
đơn vị cũ kiểu Ecanix vẫn nhận ra hàng (Tuyền chốt 30/11/2026, sửa 03/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_ke_don_het_lo_db.py

7. Bàn khám kê thuốc hết hàng → LƯU ĐƯỢC (03/12 gỡ luật 30/11 ở bàn khám); kê tên lạ
   → 422 và KHÔNG có dòng drug_catalog mới (luật 24/09 tự thêm danh mục đã bỏ);
   quầy "lấy thêm" thuốc hết hàng → vẫn 422.
8. Vật tư hết vẫn kê / thu như cũ (tồn âm được phép).
10. Dòng đơn vị cũ "hộp 60 viên", lô đơn vị "hộp" → vẫn là còn hàng.
"""

# ruff: noqa: F811 — fixture `q` được IMPORT.

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest

from clinicai.api.exceptions import ValidationError
from clinicai.core.clock import hom_nay_vn
from clinicai.services.dinh_chinh_don import luu_don_chua_ky
from clinicai.services.quay_thuoc_service import QuayThuocService
from tests.lo_thu import cap_lo
from tests.services.test_bio_chi_dinh_db import _vat_tu
from tests.services.test_luot_kham_service_db import CLINIC
from tests.services.test_tien_thuoc_cp1_db import (  # noqa: F401
    Quay,
    _hd,
    _nhap_lo,
    _thuoc,
    q,
)
from tests.services.test_tien_thuoc_cp3_db import _thu

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _mac_dinh_prod(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0")
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "1")


async def _luu(q: Quay, dong: list[dict[str, Any]]) -> dict[str, Any]:
    pid = await q.pool.fetchval(
        "SELECT clinic_patient_id::text FROM visit WHERE visit_id = $1::uuid",
        q.visit_id,
    )
    async with q.pool.acquire() as conn, conn.transaction():
        return await luu_don_chua_ky(
            conn,
            visit_id=q.visit_id,
            clinic_id=CLINIC,
            clinic_patient_id=pid,
            prescriptions=dong,
            created_by=q.bac_si.staff_id,
            identity=q.bac_si,
            ly_do=None,
        )


async def _dong_don(q: Quay) -> list[dict[str, Any]]:
    return [
        dict(r)
        for r in await q.pool.fetch(
            "SELECT id::text, drug_catalog_id::text, drug_name_raw, quantity,"
            " dosage_instructions FROM prescription WHERE visit_id = $1::uuid"
            " AND removed_at IS NULL ORDER BY created_at, id",
            q.visit_id,
        )
    ]


async def _thuoc_het(q: Quay, ten: str) -> str:
    """Thuốc CÓ ở quầy nhưng lô đã về 0 — "hết hàng" thật (03/12: thuốc chưa từng
    có lô thì bàn khám không kê được)."""
    thuoc = await _thuoc(q, ten=ten)
    await cap_lo(q.pool, thuoc, so=0)
    return thuoc


def _gui(r: dict[str, Any], **doi: Any) -> dict[str, Any]:
    return {
        "id": r["id"],
        "drug_catalog_id": r["drug_catalog_id"],
        "drug_name": r["drug_name_raw"],
        "quantity": r["quantity"],
        "dosage": r["dosage_instructions"],
        **doi,
    }


async def test_7a_ban_kham_ke_thuoc_het_hang_luu_duoc(q: Quay) -> None:
    """Đường cũ 30/11 (422) → 03/12: bác sĩ kê đúng chuyên môn; quầy không thu dòng."""
    ten = f"Hết hàng {q.duoi}"
    thuoc = await _thuoc_het(q, ten)
    await _luu(q, [{"drug_catalog_id": thuoc, "drug_name": ten, "quantity": "2"}])
    assert [r["drug_catalog_id"] for r in await _dong_don(q)] == [thuoc]
    hd = await _hd(q, "thuoc")
    assert [d.het_hang for d in hd.dong_khoa] == [True] and hd.tong == 0


async def test_7f_thuoc_chua_tung_co_lo_khong_ke_duoc_dong_cu_van_giu(q: Quay) -> None:
    """Tuyền 03/12: bàn khám kê thuốc ở kho / quầy (lô về 0 vẫn được), KHÔNG kê thuốc
    chỉ nằm trong danh mục. Dòng đã kê từ trước giữ nguyên thuốc thì vẫn lưu được."""
    ten = f"Chỉ danh mục {q.duoi}"
    rong = await _thuoc(q, ten=ten)
    with pytest.raises(ValidationError, match="chưa có ở kho / quầy"):
        await _luu(q, [{"drug_catalog_id": rong, "drug_name": ten, "quantity": "1"}])
    with pytest.raises(ValidationError, match="chưa có ở kho / quầy"):  # gõ tên
        await _luu(q, [{"drug_name": ten, "quantity": "1"}])
    assert await _dong_don(q) == []
    # Dòng cũ (kê lúc thuốc còn lô, nay lô không còn ở cơ sở) — giữ thuốc thì lưu được.
    await cap_lo(q.pool, rong, so=0)
    await _luu(q, [{"drug_catalog_id": rong, "drug_name": ten, "quantity": "1"}])
    await q.pool.execute(
        "DELETE FROM drug_batch WHERE drug_catalog_id = $1::uuid", rong
    )
    (cu,) = await _dong_don(q)
    await _luu(q, [_gui(cu, quantity="2")])
    assert [r["quantity"] for r in await _dong_don(q)] == ["2"]


async def test_7b_ke_ten_la_422_khong_de_danh_muc(q: Quay) -> None:
    ten = f"Thuốc gõ tay {uuid.uuid4().hex[:8]}"
    with pytest.raises(ValidationError, match="không có trong danh mục"):
        await _luu(q, [{"drug_name": ten, "quantity": "1 hộp"}])
    assert not await q.pool.fetchval(
        "SELECT count(*) FROM drug_catalog WHERE name_raw = $1", ten
    )


async def test_7c_ke_ten_trung_thuoc_co_hang_tu_gan_ma(q: Quay) -> None:
    ten = f"Có hàng {q.duoi}"
    thuoc = await _thuoc(q, ten=ten)
    await _nhap_lo(q, thuoc, 10)
    await _luu(q, [{"drug_name": f"  {ten.upper()} ", "quantity": "2 viên"}])
    assert [r["drug_catalog_id"] for r in await _dong_don(q)] == [thuoc]


async def test_7d_sua_don_cu_thuoc_nay_het_van_luu_them_duoc(q: Quay) -> None:
    ten = f"Sắp hết {q.duoi}"
    thuoc = await _thuoc(q, ten=ten)
    lo = await _nhap_lo(q, thuoc, 10)
    await _luu(q, [{"drug_catalog_id": thuoc, "drug_name": ten, "quantity": "2 viên"}])
    await q.pool.execute(  # nay hết: lô duy nhất quá hạn
        "UPDATE drug_batch SET expiry_date = $2 WHERE id = $1::uuid",
        lo,
        hom_nay_vn() - timedelta(days=1),
    )
    (cu,) = await _dong_don(q)
    await _luu(q, [_gui(cu, dosage="Ngày 2 lần")])  # giữ thuốc, sửa hướng dẫn
    (cu,) = await _dong_don(q)
    await _luu(q, [_gui(cu, quantity="3 viên")])  # giữ thuốc, sửa số
    (sau,) = await _dong_don(q)
    assert (sau["dosage_instructions"], sau["quantity"]) == ("Ngày 2 lần", "3 viên")
    # 03/12: thêm dòng thuốc đang hết, hay đổi dòng cũ sang thuốc hết khác — lưu được.
    moi = {"drug_catalog_id": thuoc, "drug_name": ten, "quantity": "1 viên"}
    await _luu(q, [_gui(sau), moi])
    assert len(await _dong_don(q)) == 2
    khac = await _thuoc_het(q, f"Hết khác {q.duoi}")
    (a, b) = await _dong_don(q)
    await _luu(q, [_gui(a, drug_catalog_id=khac, drug_name="Hết khác"), _gui(b)])
    assert khac in [r["drug_catalog_id"] for r in await _dong_don(q)]


async def test_7e_quay_lay_them_thuoc_het_hang_422(q: Quay) -> None:
    thuoc = await _thuoc(q)
    with pytest.raises(ValidationError, match="đang hết"):
        await QuayThuocService(q.pool).luu_dong_them(
            visit_id=q.visit_id,
            dong=[{"drug_catalog_id": thuoc, "quantity": "2 viên"}],
            identity=q.thu_ngan,
        )


async def _vat_tu_trung_ma(q: Quay) -> str:
    ma = f"SP{uuid.uuid4().hex[:8]}"
    vt = await _vat_tu(q.pool, "Đầu dò trùng mã", 300_000)
    await q.pool.execute(
        "UPDATE service_price SET ma_kiotviet = $2 WHERE id = $1::uuid", vt, ma
    )
    return str(
        await q.pool.fetchval(
            "INSERT INTO drug_catalog (clinic_id, name_base, name_raw, unit_price,"
            " ma_hang, don_vi_ban) VALUES ($1::uuid, $2, $2, 300000, $3, 'cái')"
            " RETURNING id::text",
            CLINIC,
            f"Đầu dò {q.duoi}",
            ma,
        )
    )


async def test_8_vat_tu_het_van_ke_va_thu(q: Quay) -> None:
    thuoc = await _vat_tu_trung_ma(q)
    await _luu(
        q, [{"drug_catalog_id": thuoc, "drug_name": "Đầu dò", "quantity": "1 cái"}]
    )
    hd = await _hd(q, "thuoc")
    assert hd.dong_khoa == [] and hd.tong == 300_000
    assert (await _thu(q))["status"] == "PAID"


async def test_10_don_vi_cu_hop_60_vien_lo_hop_van_con_hang(q: Quay) -> None:
    ten = f"Ecanix thử {q.duoi}"
    thuoc = await _thuoc(q, ten=ten, gia=10_000)
    await q.pool.execute(
        "UPDATE drug_catalog SET don_vi_ban = 'viên' WHERE id = $1::uuid", thuoc
    )
    await q.pool.execute(
        "INSERT INTO thuoc_quy_doi (clinic_id, drug_catalog_id, don_vi, he_so,"
        " gia, dang_ban) VALUES ($1::uuid, $2::uuid, 'hộp', 60, 600000, true)",
        CLINIC,
        thuoc,
    )
    lo = str(
        await q.pool.fetchval(
            "INSERT INTO drug_batch (clinic_id, drug_catalog_id, batch_code,"
            " expiry_date, unit, location_id, noi_chua)"
            " SELECT $1::uuid, $2::uuid, $3, $4, 'hộp', l.id, 'QUAY'"
            " FROM clinic_location l WHERE l.clinic_id = $1::uuid AND l.is_active"
            " ORDER BY l.created_at, l.id LIMIT 1 RETURNING id::text",
            CLINIC,
            thuoc,
            f"EC-{uuid.uuid4().hex[:8]}",
            hom_nay_vn() + timedelta(days=300),
        )
    )
    await q.pool.execute(
        "INSERT INTO inventory_txn (clinic_id, drug_batch_id, txn_type, quantity,"
        " performed_by_staff_id) VALUES ($1::uuid, $2::uuid, 'RECEIVE', 3,"
        " $3::uuid)",
        CLINIC,
        lo,
        q.duoc_si.staff_id,
    )
    await _luu(
        q, [{"drug_catalog_id": thuoc, "drug_name": ten, "quantity": "1 hộp 60 viên"}]
    )
    hd = await _hd(q, "thuoc")
    assert hd.dong_khoa == [], [d.ly_do_khoa for d in hd.dong_khoa]
    await _thu(q)
    assert Decimal(
        str(
            await q.pool.fetchval(
                "SELECT quantity_on_hand FROM drug_batch WHERE id = $1::uuid", lo
            )
        )
    ) == Decimal(2)


async def test_7f_dong_cu_khong_ma_sua_so_va_cach_dung_van_luu(q: Quay) -> None:
    """Dòng kê từ trước 30/11, gõ tay không mã: giữ nguyên thuốc mà sửa số / cách
    dùng thì vẫn lưu được — và vẫn không đẻ dòng danh mục."""
    ten = f"Thuốc cũ gõ tay {uuid.uuid4().hex[:8]}"
    await q.pool.execute(
        "INSERT INTO prescription (clinic_id, source_ref, visit_id, clinic_patient_id,"
        " drug_name_raw, quantity, quantity_num, unit)"
        " SELECT $1::uuid, $2, v.visit_id, v.clinic_patient_id, $3, '2 viên', 2,"
        " 'viên' FROM visit v WHERE v.visit_id = $4::uuid",
        CLINIC,
        f"test-rx-{uuid.uuid4().hex}",
        ten,
        q.visit_id,
    )
    (cu,) = await _dong_don(q)
    await _luu(q, [_gui(cu, quantity="3 viên")])
    (cu,) = await _dong_don(q)
    await _luu(q, [_gui(cu, dosage="Ngày 1 lần")])
    (sau,) = await _dong_don(q)
    assert (sau["quantity"], sau["dosage_instructions"]) == ("3 viên", "Ngày 1 lần")
    assert sau["drug_catalog_id"] is None
    assert not await q.pool.fetchval(
        "SELECT count(*) FROM drug_catalog WHERE name_raw = $1", ten
    )
