"""Ghi phiếu khách trả thuốc (loại HOAN).

Thuốc về ĐÚNG lô đã giao (`RETURN_RECEIVED`, FK ép lô) và bán lại được ngay
(`disposition = 'BAN_LAI'` cùng giao dịch — Tuyền 03/12: "coi như thuốc mới"). Cơ sở
tách kho / quầy mà lô đang ở nơi khác nơi nhập về thì thêm một phiếu chuyển đi kèm.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import asyncpg

from clinicai.api.exceptions import ConflictError
from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import hom_nay_vn
from clinicai.events.catalogue import KhachTraThuoc
from clinicai.events.emit import emit_event, nguoi
from clinicai.services.khach_tra_thuoc.kiem import (
    SQL_GIAO,
    Dong,
    cac_dong,
    noi_ve_bat_buoc,
    ten_khach,
    yeu_cau,
)
from clinicai.services.kho_thuoc_service import (
    _chuyen_cac_dong,
    _khoa,
    _mo_phieu,
    _phieu_da_co,
)
from clinicai.services.phan_lo_service import khoa_lo
from clinicai.services.pharmacy_service import PharmacyService, ghi_nhat_ky


async def phat_tra_thuoc(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    *,
    hoan_tac: bool,
    phieu_id: str,
    khach_id: str,
    luot: set[str],
    tong: Decimal | int,
) -> None:
    """Sự kiện cho bên nghe (sổ doanh thu; chặng 3: sổ nghĩa vụ). Dòng `event_log`
    `pharmacy.khach_tra_thuoc*` vẫn ghi — đó là nhật ký thao tác, không phải sự kiện.
    Tên sự kiện viết chữ ngay ở `ten=` để test dây chết đọc được."""
    p = KhachTraThuoc(
        phieu_kho_id=phieu_id,
        clinic_patient_id=khach_id,
        visit_ids=sorted(luot),
        so_tien=int(tong),
    )
    cid, boi = identity.clinic_id, nguoi(identity)
    if hoan_tac:
        await emit_event(
            conn,
            ten="medicine.customer_return_undone",
            clinic_id=cid,
            aggregate_id=phieu_id,
            payload=p,
            boi=boi,
        )
    else:
        await emit_event(
            conn,
            ten="medicine.returned_by_customer",
            clinic_id=cid,
            aggregate_id=phieu_id,
            payload=p,
            boi=boi,
        )


async def ghi_phieu_hoan(
    pool: asyncpg.Pool,
    *,
    identity: StaffIdentity,
    khoa_gui: Any,
    clinic_patient_id: str,
    noi_ve: Any,
    dong: Any,
) -> dict[str, Any]:
    """Ghi MỘT phiếu HOAN cho cả lần khách trả, một giao dịch: dòng nào lỗi thì cả
    phiếu không vào. Gửi lại cùng khoá → trả phiếu đã ghi."""
    khoa = _khoa(khoa_gui if isinstance(khoa_gui, str) else None)
    yc = yeu_cau(dong)
    try:
        async with pool.acquire() as conn:
            cu = await _phieu_da_co(conn, identity, khoa)
            if cu is not None:
                return cu
            async with conn.transaction():
                return await _ghi_trong(
                    conn,
                    identity,
                    khoa=khoa,
                    khach_id=clinic_patient_id,
                    noi_ve_vao=noi_ve,
                    yc=yc,
                )
    except asyncpg.UniqueViolationError as exc:
        if getattr(exc, "constraint_name", "") != "uq_phieu_kho_khoa":
            raise
        async with pool.acquire() as conn:
            cu = await _phieu_da_co(conn, identity, khoa)
        if cu is None:
            raise
        return cu


async def khoa_cac_luot(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    luot_don: set[tuple[str, str]],
    lo_ids: list[str],
) -> None:
    """Khoá lượt → dòng đơn → lô, theo thứ tự cố định (cùng thứ tự lần thu)."""
    svc = PharmacyService.__new__(PharmacyService)
    for _luot, rx in sorted(luot_don):
        await svc._khoa_theo_luot(conn, identity, rx, cho_lich_su=True)
    await khoa_lo(conn, clinic_id=identity.clinic_id, lo_ids=lo_ids)


async def _ghi_trong(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    *,
    khoa: str,
    khach_id: str,
    noi_ve_vao: Any,
    yc: dict[str, Decimal],
) -> dict[str, Any]:
    khach = await ten_khach(conn, identity.clinic_id, khach_id)
    noi_ve = await noi_ve_bat_buoc(conn, identity, noi_ve_vao)
    giao = await conn.fetch(SQL_GIAO, identity.clinic_id, list(yc), khach_id)
    await khoa_cac_luot(
        conn,
        identity,
        {(g["visit_id"], g["prescription_id"]) for g in giao},
        [g["lo_id"] for g in giao],
    )
    cac = await cac_dong(
        conn, identity, khach_id=khach_id, khach=khach, yc=yc, noi_ve=noi_ve
    )
    loi = next((d.loi for d in cac if d.loi), None)
    if loi:
        raise ConflictError(loi)
    ngay = hom_nay_vn()
    phieu_id, ma = await _mo_phieu(
        conn,
        identity,
        loai="HOAN",
        khoa_gui=khoa,
        ly_do=f"Khách {khach} trả {len(cac)} dòng thuốc ngày {ngay.day}/{ngay.month}",
        noi_ve=noi_ve,
        khach=khach_id,
    )
    chuyen: list[tuple[str, Decimal, str | None]] = []
    for d in cac:
        await _ghi_dong_tra(conn, identity, phieu_id=phieu_id, d=d)
        if noi_ve is not None and d.giao["noi_chua"] != noi_ve:
            chuyen.append((d.giao["lo_id"], d.luong, None))
    if chuyen and noi_ve is not None:
        await _chuyen_theo(conn, identity, khoa=khoa, ma=ma, noi_ve=noi_ve, dong=chuyen)
    tong = sum(d.tien or 0 for d in cac)
    await ghi_nhat_ky(
        conn,
        identity=identity,
        event_type="pharmacy.khach_tra_thuoc",
        aggregate_type="phieu_kho",
        aggregate_id=phieu_id,
        payload={"ma_phieu": ma, "so_dong": len(cac), "tong_tien": tong},
    )
    await phat_tra_thuoc(
        conn,
        identity,
        hoan_tac=False,
        phieu_id=phieu_id,
        khach_id=khach_id,
        luot={str(g["visit_id"]) for g in giao},
        tong=tong,
    )
    return {
        "ok": True,
        "id": phieu_id,
        "ma_phieu": ma,
        "loai": "HOAN",
        "tong_tien": tong,
        "gui_lai": False,
    }


async def _ghi_dong_tra(
    conn: asyncpg.Connection, identity: StaffIdentity, *, phieu_id: str, d: Dong
) -> None:
    g = d.giao
    tra_id = await conn.fetchval(
        """
        INSERT INTO public.drug_return
            (clinic_id, visit_id, prescription_id, original_dispense_txn_id,
             allocation_id, drug_batch_id, returned_qty, reason, returned_by,
             so_luong_ban, phieu_kho_id)
        VALUES ($1::uuid, $2::uuid, $3::uuid, $4::uuid, $5::uuid, $6::uuid, $7, $8,
                $9::uuid, $10, $11::uuid)
        RETURNING id::text
        """,
        identity.clinic_id,
        g["visit_id"],
        g["prescription_id"],
        g["dispense_txn_id"],
        g["allocation_id"],
        g["lo_id"],
        d.luong,
        d.ly_do,
        identity.staff_id,
        d.so_ban,
        phieu_id,
    )
    await PharmacyService._ghi_so_trong(
        conn,
        identity=identity,
        drug_batch_id=g["lo_id"],
        txn_type="RETURN_RECEIVED",
        quantity=d.luong,
        reason=d.ly_do,
        ref_type="drug_return",
        ref_id=tra_id,
    )
    # Bán lại được ngay — "coi như thuốc mới" (Tuyền 03/12), không qua hàng chờ kiểm.
    await conn.execute(
        "UPDATE public.drug_return SET disposition = 'BAN_LAI',"
        " disposition_by = $2::uuid, disposition_at = now()"
        " WHERE id = $1::uuid",
        tra_id,
        identity.staff_id,
    )
    await conn.execute(
        """
        INSERT INTO public.tien_hoan_thuoc
            (clinic_id, phieu_kho_id, drug_return_id, payment_bill_line_id,
             so_luong_ban, so_tien, tao_boi)
        VALUES ($1::uuid, $2::uuid, $3::uuid, $4::uuid, $5, $6, $7::uuid)
        """,
        identity.clinic_id,
        phieu_id,
        tra_id,
        d.bill_line_id,
        d.so_ban if d.so_ban is not None else d.luong,
        d.tien or 0,
        identity.staff_id,
    )


async def _chuyen_theo(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    *,
    khoa: str,
    ma: str,
    noi_ve: str,
    dong: list[tuple[str, Decimal, str | None]],
) -> None:
    """Lô đang ở nơi kia → phiếu chuyển đi kèm (khoá `<khoá>:chuyen`), cùng giao
    dịch. Không kiểm "chờ gán lô" (hoan_tac=True): thuốc này vừa vào, không rút
    phần nào của quầy."""
    huong = "KHO_QUAY" if noi_ve == "QUAY" else "QUAY_KHO"
    ly_do = f"Khách trả thuốc — phiếu {ma}"
    cid, cma = await _mo_phieu(
        conn,
        identity,
        loai="CHUYEN",
        khoa_gui=f"{khoa}:chuyen",
        huong=huong,
        ly_do=ly_do,
    )
    await _chuyen_cac_dong(
        conn,
        identity,
        huong=huong,
        dong=dong,
        phieu_id=cid,
        ma=cma,
        ly_do=ly_do,
        hoan_tac=True,
    )
