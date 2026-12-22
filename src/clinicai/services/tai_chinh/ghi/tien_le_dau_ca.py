"""Tiền lẻ đầu ca — khoản cấp cho thu ngân để thối lại (bảng ``tien_le_dau_ca``).

Không phải tiền thu: không vào thực thu, doanh thu hay sổ nào. Chỉ thêm — sửa là ghi
dòng mới, bỏ là dòng mới không có số tiền; dòng mới nhất là dòng đang dùng.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import asyncpg

from clinicai.api.exceptions import ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import now_vn
from clinicai.services.audit import record_event
from clinicai.services.cashier_scope_service import CashierScopeService
from clinicai.services.gio_ca_theo_ngay import ca_cua_gio, settings_ca_ngay

#: Trần chống gõ thừa số 0; tiền lẻ thật chỉ vài trăm nghìn tới vài triệu.
TRAN_TIEN_LE = 50_000_000

_DOC_SQL = """
SELECT x.*, s.full_name AS ten
  FROM (SELECT DISTINCT ON (t.nguoi, t.ngay, t.ca)
               t.nguoi::text AS nguoi_id, t.ngay, t.ca, t.so_tien, t.ghi_chu, t.luc
          FROM public.tien_le_dau_ca t
         WHERE t.clinic_id = $1::uuid AND t.quay = $2
           AND t.ngay BETWEEN $3 AND $4
           AND ($5::uuid IS NULL OR t.nguoi = $5::uuid)
           AND ($6::uuid IS NULL OR t.location_id = $6::uuid)
         ORDER BY t.nguoi, t.ngay, t.ca, t.id DESC) x
  LEFT JOIN public.staff s ON s.id::text = x.nguoi_id
 WHERE x.so_tien IS NOT NULL
 ORDER BY x.ngay, x.ca, s.full_name
"""


async def doc_tien_le(
    conn: asyncpg.Connection,
    clinic_id: str,
    *,
    quay: str,
    tu: date,
    den: date,
    nguoi: str | None,
    co_so: str | None,
) -> list[dict[str, Any]]:
    """Khoản đang dùng của từng (người, ngày, ca); khoản đã bỏ không hiện."""
    rows = await conn.fetch(_DOC_SQL, clinic_id, quay, tu, den, nguoi, co_so)
    return [{**dict(r), "so_tien": int(r["so_tien"])} for r in rows]


async def ghi_tien_le(
    pool: asyncpg.Pool,
    identity: StaffIdentity,
    *,
    quay: str,
    so_tien: int | None,
    ghi_chu: str | None,
    co_so: str | None,
) -> dict[str, Any]:
    """Ghi khoản của CHÍNH người bấm, ca đang làm. Phải đang trực đúng quầy (cùng
    cửa với lệnh thu tiền). ``so_tien`` rỗng = bỏ khoản đã ghi."""
    if so_tien is not None and not 0 <= so_tien <= TRAN_TIEN_LE:
        raise ValidationError("Tiền lẻ đầu ca phải từ 0đ tới 50.000.000đ.")
    scope = await CashierScopeService(pool).authorize_active(
        identity, kind=quay, co_so=co_so
    )
    luc = now_vn()
    cid = identity.clinic_id
    async with pool.acquire() as conn, conn.transaction():
        ca = ca_cua_gio(luc, await settings_ca_ngay(conn, cid, luc.date()))
        rid = await conn.fetchval(
            "INSERT INTO public.tien_le_dau_ca"
            " (clinic_id, location_id, nguoi, ngay, ca, quay, so_tien, ghi_chu)"
            " VALUES ($1::uuid, $2::uuid, $3::uuid, $4, $5, $6, $7, $8) RETURNING id",
            cid,
            scope.identity.location_id,
            identity.staff_id,
            luc.date(),
            ca,
            quay,
            so_tien,
            (ghi_chu or "").strip()[:300] or None,
        )
        await record_event(
            conn,
            event_type="cashier.shift_float_recorded",
            aggregate_type="staff",
            aggregate_id=identity.staff_id,
            identity=identity,
            origin="api:cashier.tien-le",
            payload={"id": rid, "quay": quay, "ca": ca, "so_tien": so_tien},
        )
    return {"ca": ca, "so_tien": so_tien}


__all__ = ["TRAN_TIEN_LE", "doc_tien_le", "ghi_tien_le"]
