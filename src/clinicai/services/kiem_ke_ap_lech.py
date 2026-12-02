"""Ghi sổ điều chỉnh theo kiểm ca (`ADJUST`, ref `kiem_ke_ca`) và cách CHIA lệch cũ.

Chuyển nguyên văn từ `kiem_ke_ca_service` (02/12/2026) để file ấy không vượt trần
khi thêm đếm theo lô (`kiem_ca_theo_lo`). Cách chia chỉ còn cho phần lệch không biết
thuộc lô nào: phiếu không có dòng lô, và "đã giao chưa gắn lô".
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.services.pharmacy_service import DIEU_CHINH, PharmacyService

KHONG_DU_TON = (
    "Quầy không còn đủ tồn để trừ hết phần lệch — thuốc đã đi sau lúc đếm. "
    "Đếm lại rồi lập phiếu kiểm đột xuất."
)


async def ghi_adjust(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    lo_id: str,
    so: Decimal,
    phieu_id: str,
    ly: str,
    *,
    ref_type: str = "kiem_ke_ca",
) -> None:
    await PharmacyService._ghi_so_trong(
        conn,
        identity=identity,
        drug_batch_id=lo_id,
        txn_type=DIEU_CHINH,
        quantity=so,
        reason=f"Điều chỉnh theo kiểm kê: {ly}",
        ref_type=ref_type,
        ref_id=phieu_id,
    )


async def ap_lech_chia(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    co_so: str,
    thuoc: str,
    don_vi: str,
    can: Decimal,
    phieu_id: str,
    ly: str,
    *,
    ref_type: str = "kiem_ke_ca",
) -> tuple[Decimal, list[dict[str, Any]], str | None]:
    """Ghi `ADJUST` cho phần lệch `can` trên các lô QUẦY của (thuốc, đơn vị). Người
    gọi đã khoá lô. Lệch dương cộng vào lô nhập gần nhất (thuốc thừa nhiều khả năng
    là hàng vừa về); lệch âm trừ lô gần hết hạn trước (FEFO), không xuống dưới 0.
    Trả (số đã ghi, các lô đã ghi, câu nói phần chưa ghi được và cách xử lý)."""
    lo = await conn.fetch(
        "SELECT id::text, batch_code, quantity_on_hand FROM public.drug_batch"
        " WHERE clinic_id = $1::uuid AND location_id = $2::uuid AND noi_chua"
        " = 'QUAY' AND drug_catalog_id = $3::uuid AND lower(btrim(unit)) = $4"
        " ORDER BY expiry_date NULLS LAST, received_at, id",
        identity.clinic_id,
        co_so,
        thuoc,
        don_vi,
    )
    if can > 0:
        if not lo:
            return (
                Decimal(0),
                [],
                "Quầy chưa có lô nào của thuốc này theo đơn vị này để cộng — chuyển "
                "lô từ kho ra quầy hoặc nhập lô, rồi lập phiếu kiểm đột xuất.",
            )
        dich = await conn.fetchrow(
            "SELECT id::text, batch_code FROM public.drug_batch WHERE id ="
            " ANY($1::uuid[]) ORDER BY received_at DESC NULLS LAST, id DESC LIMIT 1",
            [b["id"] for b in lo],
        )
        assert dich is not None
        await ghi_adjust(
            conn, identity, dich["id"], can, phieu_id, ly, ref_type=ref_type
        )
        return can, [{"lo": dich["batch_code"], "so_luong": float(can)}], None
    con = -can
    ghi: list[dict[str, Any]] = []
    for b in lo:
        if con <= 0:
            break
        lay = min(Decimal(str(b["quantity_on_hand"])), con)
        if lay <= 0:
            continue
        await ghi_adjust(conn, identity, b["id"], -lay, phieu_id, ly, ref_type=ref_type)
        ghi.append({"lo": b["batch_code"], "so_luong": float(-lay)})
        con -= lay
    if con > 0:
        return can + con, ghi, KHONG_DU_TON
    return can, ghi, None
