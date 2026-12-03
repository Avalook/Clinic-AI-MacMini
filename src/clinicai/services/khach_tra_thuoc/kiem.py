"""Kiểm các dòng khách trả (thuộc khách này? còn trả được?), tính tiền + lý do khuôn —
dùng chung cho xem trước (popup) và ghi phiếu (`ghi`)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import asyncpg

from clinicai.api.exceptions import ConflictError, NotFoundError, ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import hom_nay_vn
from clinicai.services.khach_tra_thuoc.luat import (
    NOI_VE,
    doc_so_tra,
    ly_do_tra,
    so_gon,
    ten_thuoc,
)
from clinicai.services.khach_tra_thuoc.tien import so_ban_cua, tien_tra
from clinicai.services.pharmacy_service import tach_kho_quay_bat

TOI_DA_DONG = 30

SQL_GIAO = """
SELECT t.id::text AS dispense_txn_id, t.ref_id::text AS prescription_id,
       t.allocation_id::text, t.drug_batch_id::text AS lo_id, -t.quantity AS da_giao,
       public.so_da_tra(t.clinic_id, t.id) AS da_tra,
       p.visit_id::text, p.drug_catalog_id::text, p.unit, p.drug_name_raw,
       b.batch_code, b.unit AS don_vi_lo, b.noi_chua,
       c.name_base, c.name_raw, c.variant,
       EXISTS (SELECT 1 FROM public.inventory_txn x
                WHERE x.clinic_id = t.clinic_id AND x.txn_type = 'DISPENSE_REVERSAL'
                  AND x.reverses_txn_id = t.id) AS da_hoan_tac
  FROM public.inventory_txn t
  JOIN public.prescription p ON p.id = t.ref_id AND p.clinic_id = t.clinic_id
       /* rx:gom-ca-lich-su: thuốc đã giao vẫn trả được dù dòng đã đính chính */
  JOIN public.drug_batch b ON b.id = t.drug_batch_id AND b.clinic_id = t.clinic_id
  LEFT JOIN public.drug_catalog c ON c.id = p.drug_catalog_id
 WHERE t.clinic_id = $1::uuid AND t.id = ANY($2::uuid[])
   AND t.txn_type = 'DISPENSE' AND t.ref_type = 'prescription'
   AND p.clinic_patient_id = $3::uuid
"""


@dataclass
class Dong:
    giao: asyncpg.Record
    luong: Decimal
    ly_do: str
    so_ban: Decimal | None = None
    tien: int | None = None
    bill_line_id: str | None = None
    loi: str | None = None


def yeu_cau(dong: Any) -> dict[str, Decimal]:
    """[{dispense_txn_id, so_luong}] → {id: số}; dòng trống / 0 / rác bỏ qua."""
    if not isinstance(dong, list) or not dong:
        raise ValidationError("Nhập số lượng trả ở ít nhất một dòng.")
    if len(dong) > TOI_DA_DONG:
        raise ValidationError(f"Một phiếu tối đa {TOI_DA_DONG} dòng.")
    ra: dict[str, Decimal] = {}
    for d in dong:
        if not isinstance(d, dict):
            continue
        ma = str(d.get("dispense_txn_id") or "").strip()
        so = doc_so_tra(d.get("so_luong"))
        if ma and so is not None:
            ra[ma] = ra.get(ma, Decimal(0)) + so
    if not ra:
        raise ValidationError("Nhập số lượng trả ở ít nhất một dòng.")
    return ra


async def ten_khach(conn: asyncpg.Connection, clinic_id: str, khach_id: str) -> str:
    ten = await conn.fetchval(
        "SELECT full_name FROM public.patient"
        " WHERE clinic_id = $1::uuid AND clinic_patient_id = $2::uuid",
        clinic_id,
        khach_id,
    )
    if ten is None:
        raise NotFoundError("Không tìm thấy khách này.")
    return str(ten)


async def cac_dong(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    *,
    khach_id: str,
    khach: str,
    yc: dict[str, Decimal],
    noi_ve: str | None,
) -> list[Dong]:
    """Đọc từng lần giao, kiểm "thuộc khách này" và "còn trả được", tính tiền + lý do.
    Lỗi từng dòng nằm ở `loi` (màn tô đỏ), không ném."""
    rows = {
        r["dispense_txn_id"]: r
        for r in await conn.fetch(SQL_GIAO, identity.clinic_id, list(yc), khach_id)
    }
    ra: list[Dong] = []
    for ma, luong in yc.items():
        g = rows.get(ma)
        if g is None:
            raise NotFoundError("Có dòng không phải thuốc đã giao cho khách này.")
        ten = ten_thuoc(
            g["name_base"], g["name_raw"] or g["drug_name_raw"], g["variant"]
        )
        d = Dong(
            g,
            luong,
            ly_do_tra(
                khach=khach,
                thuoc=ten,
                so_luong=luong,
                don_vi=g["don_vi_lo"],
                lo=g["batch_code"],
                noi_ve=noi_ve,
                ngay=hom_nay_vn(),
            ),
        )
        con = Decimal(str(g["da_giao"])) - Decimal(str(g["da_tra"]))
        if g["da_hoan_tac"]:
            d.loi = "Lần giao này đã hoàn tác — thuốc đã về quầy."
        elif luong > con:
            d.loi = f"Trả {so_gon(luong)} vượt số còn trả được ({so_gon(con)})."
        else:
            await _tinh_tien(conn, identity, d)
        ra.append(d)
    return ra


async def _tinh_tien(
    conn: asyncpg.Connection, identity: StaffIdentity, d: Dong
) -> None:
    g = d.giao
    try:
        d.so_ban = await so_ban_cua(
            conn,
            identity,
            {"drug_catalog_id": g["drug_catalog_id"], "unit": g["unit"]},
            g["prescription_id"],
            d.luong,
            g["don_vi_lo"],
        )
    except ConflictError as exc:
        d.loi = exc.message
        return
    t = await tien_tra(
        conn, identity, prescription_id=g["prescription_id"], so_luong_ban=d.so_ban
    )
    d.tien, d.bill_line_id = t.tien, t.bill_line_id


async def noi_ve_bat_buoc(
    conn: asyncpg.Connection, identity: StaffIdentity, v: Any
) -> str | None:
    """Cơ sở tách kho / quầy thì BẮT chọn nơi nhập về; chưa tách thì không có nơi."""
    if not await tach_kho_quay_bat(conn, identity):
        return None
    if v not in NOI_VE:
        raise ValidationError("Chọn nhập thuốc về Quầy hay Kho.")
    return str(v)


async def xem_truoc_tra(
    pool: asyncpg.Pool,
    *,
    identity: StaffIdentity,
    clinic_patient_id: str,
    noi_ve: Any,
    dong: Any,
) -> dict[str, Any]:
    """Tiền trả lại + lý do theo khuôn cho từng dòng, chưa ghi gì."""
    yc = yeu_cau(dong)
    async with pool.acquire() as conn:
        khach = await ten_khach(conn, identity.clinic_id, clinic_patient_id)
        tach = await tach_kho_quay_bat(conn, identity)
        noi = str(noi_ve) if tach and noi_ve in NOI_VE else None
        cac = await cac_dong(
            conn,
            identity,
            khach_id=clinic_patient_id,
            khach=khach,
            yc=yc,
            noi_ve=noi,
        )
    return {
        "dong": [
            {
                "dispense_txn_id": d.giao["dispense_txn_id"],
                "so_luong": d.luong,
                "tien": d.tien,
                "ly_do": d.ly_do,
                "loi": d.loi,
            }
            for d in cac
        ],
        "tong_tien": sum(d.tien or 0 for d in cac if d.loi is None),
        "co_loi": any(d.loi for d in cac),
    }
