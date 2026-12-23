"""Hoàn tác một phiếu khách trả thuốc — ghi bù, không sửa bản cũ (luật 4).

Bốn phần, một giao dịch: (1) phiếu chuyển đi kèm (nếu có) được chuyển ngược;
(2) phiếu HOAN mới `hoan_tac_cua` phiếu gốc (mỗi phiếu một lần — UNIQUE ở Postgres);
(3) `ADJUST` âm đúng số đã nhận trên đúng lô — lô đã bán bớt thì từ chối, nói rõ;
(4) dòng tiền âm ở `tien_hoan_thuoc`. `so_da_tra` bỏ lần trả của phiếu đã hoàn tác,
nên khách trả lại được nếu ghi nhầm.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import asyncpg

from clinicai.api.exceptions import ConflictError, NotFoundError, ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.services.khach_tra_thuoc.ghi import khoa_cac_luot, phat_tra_thuoc
from clinicai.services.khach_tra_thuoc.luat import (
    cau_lan_giao_da_dong,
    so_gon,
    ten_thuoc,
)
from clinicai.services.kho_thuoc_service import (
    _chuyen_cac_dong,
    _khoa,
    _mo_phieu,
    _phieu_da_co,
)
from clinicai.services.pharmacy_service import PharmacyService, ghi_nhat_ky
from clinicai.services.tai_chinh.vi import chan_vi_am

_SQL_DONG = """
SELECT r.id::text, r.visit_id::text, r.prescription_id::text,
       r.drug_batch_id::text AS lo_id, r.returned_qty,
       t.payment_bill_line_id::text, t.so_luong_ban, t.so_tien
  FROM public.drug_return r
  LEFT JOIN public.tien_hoan_thuoc t
    ON t.drug_return_id = r.id AND t.phieu_kho_id = r.phieu_kho_id
 WHERE r.clinic_id = $1::uuid AND r.phieu_kho_id = $2::uuid
 ORDER BY r.id
"""


async def hoan_tac_phieu_hoan(
    pool: asyncpg.Pool,
    *,
    identity: StaffIdentity,
    khoa_gui: Any,
    phieu_id: str,
    ly_do: Any,
) -> dict[str, Any]:
    ly = ly_do.strip()[:500] if isinstance(ly_do, str) else ""
    if len(ly) < 3:
        raise ValidationError("Ghi lý do hoàn tác (tối thiểu 3 ký tự).")
    khoa = _khoa(khoa_gui if isinstance(khoa_gui, str) else None)
    try:
        async with pool.acquire() as conn:
            cu = await _phieu_da_co(conn, identity, khoa)
            if cu is not None:
                return cu
            async with conn.transaction():
                return await _hoan_tac_trong(conn, identity, khoa, phieu_id, ly)
    except asyncpg.UniqueViolationError as exc:
        ten = getattr(exc, "constraint_name", "")
        if ten == "uq_phieu_kho_hoan_tac_cua":
            raise ConflictError("Phiếu này đã hoàn tác rồi.") from exc
        if ten != "uq_phieu_kho_khoa":
            raise
        async with pool.acquire() as conn:
            cu = await _phieu_da_co(conn, identity, khoa)
        if cu is None:
            raise
        return cu


async def _hoan_tac_trong(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    khoa: str,
    phieu_id: str,
    ly: str,
) -> dict[str, Any]:
    goc = await conn.fetchrow(
        "SELECT id::text, ma_phieu, khoa_gui, noi_ve, clinic_patient_id::text"
        " FROM public.phieu_kho WHERE id = $1::uuid AND clinic_id = $2::uuid"
        " AND location_id = $3::uuid AND loai = 'HOAN' AND hoan_tac_cua IS NULL"
        " FOR UPDATE",
        phieu_id,
        identity.clinic_id,
        identity.location_id,
    )
    if goc is None:
        raise NotFoundError("Không tìm thấy phiếu khách trả thuốc này.")
    if await conn.fetchval(
        "SELECT 1 FROM public.phieu_kho WHERE hoan_tac_cua = $1::uuid", phieu_id
    ):
        raise ConflictError(f"Phiếu {goc['ma_phieu']} đã hoàn tác rồi.")
    dong = await conn.fetch(_SQL_DONG, identity.clinic_id, phieu_id)
    await khoa_cac_luot(
        conn,
        identity,
        {(d["visit_id"], d["prescription_id"]) for d in dong},
        [d["lo_id"] for d in dong],
    )
    await _chan_lan_giao_da_dong(conn, identity.clinic_id, phieu_id, goc["ma_phieu"])
    ly_do = f"Hoàn tác phiếu {goc['ma_phieu']}: {ly}"
    await _chuyen_nguoc(
        conn, identity, khoa=khoa, khoa_goc=goc["khoa_gui"], ly_do=ly_do
    )
    hoan_id, ma = await _mo_phieu(
        conn,
        identity,
        loai="HOAN",
        khoa_gui=khoa,
        ly_do=ly_do,
        hoan_tac_cua=phieu_id,
        noi_ve=goc["noi_ve"],
        khach=goc["clinic_patient_id"],
    )
    for d in dong:
        await _rut_lai(conn, identity, d, hoan_id=hoan_id, ly_do=ly_do)
    await ghi_nhat_ky(
        conn,
        identity=identity,
        event_type="pharmacy.khach_tra_thuoc_hoan_tac",
        aggregate_type="phieu_kho",
        aggregate_id=hoan_id,
        payload={"ma_phieu": ma, "hoan_tac_cua": goc["ma_phieu"], "ly_do": ly},
    )
    await phat_tra_thuoc(
        conn,
        identity,
        hoan_tac=True,
        phieu_id=hoan_id,
        khach_id=str(goc["clinic_patient_id"]),
        luot={str(d["visit_id"]) for d in dong},
        tong=0,
    )
    # Tiền trả lại đã vào ví và đã tiêu cho lượt khác → 409, cả lệnh huỷ.
    await chan_vi_am(conn, identity.clinic_id, str(goc["clinic_patient_id"]))
    return {
        "ok": True,
        "id": hoan_id,
        "ma_phieu": ma,
        "loai": "HOAN",
        "gui_lai": False,
    }


async def _chan_lan_giao_da_dong(
    conn: asyncpg.Connection, clinic_id: str, phieu_id: str, ma: str
) -> None:
    """409 nếu một lần giao của phiếu đã hoàn tác, hoặc lần thu đã huỷ: thuốc đã về lô
    đủ, rút thêm là tồn hụt. Gọi sau `khoa_cac_luot`; khoá dòng giao trước rồi mới hỏi,
    trigger `phieu_kho_go_tra_hop_le` chốt lại ở Postgres."""
    await conn.execute(
        "SELECT 1 FROM public.inventory_txn t WHERE t.clinic_id = $1::uuid"
        " AND t.id IN (SELECT r.original_dispense_txn_id FROM public.drug_return r"
        " WHERE r.clinic_id = $1::uuid AND r.phieu_kho_id = $2::uuid)"
        " ORDER BY t.id FOR UPDATE",
        clinic_id,
        phieu_id,
    )
    r = await conn.fetchrow(
        """
        SELECT z.dong, c.name_base, coalesce(c.name_raw, p.drug_name_raw) AS name_raw,
               c.variant
          FROM public.drug_return r
          CROSS JOIN LATERAL (SELECT public.lan_giao_da_dong(
                 r.clinic_id, r.original_dispense_txn_id) AS dong) z
          JOIN public.prescription p
            ON p.id = r.prescription_id AND p.clinic_id = r.clinic_id
               /* rx:gom-ca-lich-su: dòng đã đính chính vẫn có thuốc đã trả */
          LEFT JOIN public.drug_catalog c ON c.id = p.drug_catalog_id
         WHERE r.clinic_id = $1::uuid AND r.phieu_kho_id = $2::uuid
           AND z.dong IS NOT NULL
         ORDER BY z.dong DESC, r.id
         LIMIT 1
        """,
        clinic_id,
        phieu_id,
    )
    if r is not None:
        thuoc = ten_thuoc(r["name_base"], r["name_raw"], r["variant"])
        raise ConflictError(cau_lan_giao_da_dong(r["dong"], ma=ma, thuoc=thuoc))


async def _chuyen_nguoc(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    *,
    khoa: str,
    khoa_goc: str,
    ly_do: str,
) -> None:
    """Phiếu chuyển đi kèm phiếu gốc (nếu có) → phiếu chuyển ngược."""
    c = await conn.fetchrow(
        "SELECT id::text, huong FROM public.phieu_kho"
        " WHERE clinic_id = $1::uuid AND khoa_gui = $2 AND loai = 'CHUYEN'",
        identity.clinic_id,
        f"{khoa_goc}:chuyen",
    )
    if c is None:
        return
    dong = [
        (r["dich"], Decimal(str(r["so_luong"])), r["nguon"])
        for r in await conn.fetch(
            "SELECT drug_batch_id::text AS dich, drug_batch_nguon_id::text AS nguon,"
            " so_luong FROM public.phieu_kho_dong WHERE phieu_kho_id = $1::uuid"
            " ORDER BY stt",
            c["id"],
        )
    ]
    nguoc = "QUAY_KHO" if c["huong"] == "KHO_QUAY" else "KHO_QUAY"
    cid, cma = await _mo_phieu(
        conn,
        identity,
        loai="CHUYEN",
        khoa_gui=f"{khoa}:chuyen",
        huong=nguoc,
        ly_do=ly_do,
        hoan_tac_cua=c["id"],
    )
    try:
        await _chuyen_cac_dong(
            conn,
            identity,
            huong=nguoc,
            dong=dong,
            phieu_id=cid,
            ma=cma,
            ly_do=ly_do,
            hoan_tac=True,
        )
    except ConflictError as exc:
        raise ConflictError(
            f"Không hoàn tác được — thuốc khách trả đã bán / chuyển bớt: {exc.message}"
        ) from exc


async def _rut_lai(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    d: asyncpg.Record,
    *,
    hoan_id: str,
    ly_do: str,
) -> None:
    """Rút đúng số đã nhận khỏi đúng lô + dòng tiền âm."""
    luong = Decimal(str(d["returned_qty"]))
    lo = await conn.fetchrow(
        "SELECT batch_code, unit, CASE WHEN noi_chua = 'QUAY'"
        " THEN public.drug_batch_kha_dung(clinic_id, id)"
        " ELSE quantity_on_hand END AS kha_dung"
        " FROM public.drug_batch WHERE id = $1::uuid AND clinic_id = $2::uuid",
        d["lo_id"],
        identity.clinic_id,
    )
    kha = Decimal(str(lo["kha_dung"] or 0))
    if kha < luong:
        raise ConflictError(
            f"Lô {lo['batch_code']} chỉ còn {so_gon(kha)} {lo['unit'] or ''} — thuốc "
            f"khách trả ({so_gon(luong)}) đã bán bớt, không hoàn tác được."
        )
    await PharmacyService._ghi_so_trong(
        conn,
        identity=identity,
        drug_batch_id=d["lo_id"],
        txn_type="ADJUST",
        quantity=-luong,
        reason=ly_do,
        ref_type="phieu_kho",
        ref_id=hoan_id,
    )
    await conn.execute(
        """
        INSERT INTO public.tien_hoan_thuoc
            (clinic_id, phieu_kho_id, drug_return_id, payment_bill_line_id,
             so_luong_ban, so_tien, tao_boi)
        VALUES ($1::uuid, $2::uuid, $3::uuid, $4::uuid, $5, $6, $7::uuid)
        """,
        identity.clinic_id,
        hoan_id,
        d["id"],
        d["payment_bill_line_id"],
        -Decimal(str(d["so_luong_ban"] or luong)),
        -int(d["so_tien"] or 0),
        identity.staff_id,
    )
