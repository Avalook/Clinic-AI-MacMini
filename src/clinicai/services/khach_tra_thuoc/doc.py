"""Đọc cho khách trả thuốc: đơn đã giao của khách, danh sách phiếu hoàn, phiếu in."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import asyncpg

from clinicai.api.exceptions import NotFoundError, ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.core.tran import canh_bao_neu_day
from clinicai.services.ban_le_service import tim_khach_conn
from clinicai.services.khach_tra_thuoc.luat import ten_thuoc
from clinicai.services.khach_tra_thuoc.tien import tien_an_toan
from clinicai.services.pharmacy_service import tach_kho_quay_bat
from clinicai.services.quay_thu_service import ma_phieu

#: Đơn giao quá lâu thì không còn nhận trả (và màn khỏi dài).
SO_NGAY_NHAN_TRA = 180
TRAN_DONG = 200

_SQL_DA_GIAO = f"""
SELECT t.id::text AS dispense_txn_id, t.ref_id::text AS prescription_id,
       p.visit_id::text, t.performed_at AS giao_luc, b.id::text AS lo_id,
       b.batch_code, b.unit AS don_vi_lo, b.noi_chua, -t.quantity AS da_giao,
       public.so_da_tra(t.clinic_id, t.id) AS da_tra,
       c.name_base, c.name_raw, c.variant, p.drug_name_raw,
       p.drug_catalog_id::text, p.unit,
       ph.payment_cycle_id::text AS phieu_thu_id, ph.luc_thu, ph.tong_phieu
  FROM public.inventory_txn t
  JOIN public.prescription p ON p.id = t.ref_id AND p.clinic_id = t.clinic_id
       /* rx:gom-ca-lich-su: thuốc đã giao vẫn trả được dù dòng đã đính chính */
  JOIN public.drug_batch b ON b.id = t.drug_batch_id AND b.clinic_id = t.clinic_id
  LEFT JOIN public.drug_catalog c ON c.id = p.drug_catalog_id
  /* Phiếu thu chứa dòng đơn này: chỉ phiếu ĐÃ THU (phiếu huỷ rồi thu lại thì bỏ
     phiếu huỷ); còn hai phiếu đã thu thì lấy phiếu mới nhất. Không có phiếu (nợ,
     giao tay, dòng trước 19/09) → NULL, màn gom vào "Không có phiếu thu". */
  LEFT JOIN LATERAL (
    SELECT pc.payment_cycle_id, pc.amount AS tong_phieu,
           coalesce(pc.paid_at, pc.created_at) AS luc_thu
      FROM public.payment_bill_line bl
      JOIN public.payment_cycle pc
        ON pc.clinic_id = bl.clinic_id AND pc.payment_cycle_id = bl.payment_cycle_id
     WHERE bl.clinic_id = t.clinic_id AND bl.visit_id = p.visit_id
       AND bl.kind = 'thuoc' AND bl.source_type = 'prescription'
       AND bl.source_id = p.id::text
       AND pc.kind = 'thuoc' AND pc.status = 'PAID'
     ORDER BY coalesce(pc.paid_at, pc.created_at) DESC
     LIMIT 1
  ) ph ON true
 WHERE t.clinic_id = $1::uuid AND t.txn_type = 'DISPENSE'
   AND t.ref_type = 'prescription' AND p.clinic_patient_id = $2::uuid
   AND t.performed_at >= now() - interval '{SO_NGAY_NHAN_TRA} days'
   AND NOT EXISTS (SELECT 1 FROM public.inventory_txn x
                    WHERE x.clinic_id = t.clinic_id
                      AND x.txn_type = 'DISPENSE_REVERSAL'
                      AND x.reverses_txn_id = t.id)
 ORDER BY t.performed_at DESC, c.name_base, b.batch_code
 LIMIT {TRAN_DONG}
"""


async def tim_khach_tra(
    pool: asyncpg.Pool, *, identity: StaffIdentity, q: Any
) -> dict[str, Any]:
    async with pool.acquire() as conn:
        return {"items": await tim_khach_conn(conn, identity.clinic_id, q)}


async def thuoc_da_giao(
    pool: asyncpg.Pool, *, identity: StaffIdentity, clinic_patient_id: str
) -> dict[str, Any]:
    """Các lần giao (mỗi lần một lô) trong 180 ngày của khách, kèm số còn trả được và
    tiền. Lần giao đã hoàn tác không hiện; dòng đã trả hết vẫn hiện (thấy lịch sử)."""
    async with pool.acquire() as conn:
        khach = await conn.fetchrow(
            "SELECT full_name, phone_primary, patient_code FROM public.patient"
            " WHERE clinic_id = $1::uuid AND clinic_patient_id = $2::uuid",
            identity.clinic_id,
            clinic_patient_id,
        )
        if khach is None:
            raise NotFoundError("Không tìm thấy khách này.")
        rows = await conn.fetch(_SQL_DA_GIAO, identity.clinic_id, clinic_patient_id)
        canh_bao_neu_day(
            "khach_tra.da_giao", len(rows), TRAN_DONG, clinic_id=identity.clinic_id
        )
        dong = [(r, await _dong_da_giao(conn, identity, r)) for r in rows]
        tach = await tach_kho_quay_bat(conn, identity)
    return {"khach": dict(khach), "tach_kho_quay": tach, "phieu": gom_theo_phieu(dong)}


def gom_theo_phieu(
    dong: list[tuple[Any, dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Gom dòng đã giao theo phiếu thu (Tuyền 03/12: khách → phiếu → bấm bung dòng).

    Hàm thuần. Phiếu mới nhất lên đầu; dòng không có phiếu thu gom một nhóm
    "Không có phiếu thu" (id None) xếp cuối. `con_tra_duoc` = còn ít nhất một dòng
    trả được — màn chỉ hiển thị cờ này, không tự so số."""
    nhom: dict[str | None, dict[str, Any]] = {}
    for r, d in dong:
        pid = r["phieu_thu_id"]
        g = nhom.get(pid)
        if g is None:
            g = nhom[pid] = {
                "id": pid,
                "ma": ma_phieu(pid) if pid else "Không có phiếu thu",
                "luc": r["luc_thu"] if pid else d["giao_luc"],
                "tong": int(r["tong_phieu"])
                if pid and r["tong_phieu"] is not None
                else None,
                "con_tra_duoc": False,
                "dong": [],
            }
        g["dong"].append(d)
        g["con_tra_duoc"] = g["con_tra_duoc"] or not d["da_tra_het"]
    co_phieu = sorted(
        (g for k, g in nhom.items() if k), key=lambda g: g["luc"], reverse=True
    )
    return co_phieu + ([nhom[None]] if None in nhom else [])


async def _dong_da_giao(
    conn: asyncpg.Connection, identity: StaffIdentity, r: asyncpg.Record
) -> dict[str, Any]:
    da_giao = Decimal(str(r["da_giao"]))
    con = da_giao - Decimal(str(r["da_tra"]))
    tien = await tien_an_toan(
        conn,
        identity,
        don={"drug_catalog_id": r["drug_catalog_id"], "unit": r["unit"]},
        prescription_id=r["prescription_id"],
        luong=da_giao,
        don_vi_lo=r["don_vi_lo"],
        ca_dong=True,
    )
    return {
        "dispense_txn_id": r["dispense_txn_id"],
        "visit_id": r["visit_id"],
        "giao_luc": r["giao_luc"],
        "ten": ten_thuoc(
            r["name_base"], r["name_raw"] or r["drug_name_raw"], r["variant"]
        ),
        "lo": r["batch_code"],
        "noi_chua": r["noi_chua"],
        "don_vi": r["don_vi_lo"],
        "da_giao": da_giao,
        "da_tra": Decimal(str(r["da_tra"])),
        "con_tra": max(con, Decimal(0)),
        "da_tra_het": con <= 0,
        "tien": tien.tien if tien else None,
    }


_SQL_PHIEU = """
SELECT pk.id::text, pk.ma_phieu, pk.tao_luc, pk.noi_ve, pk.ly_do,
       pk.hoan_tac_cua::text, s.full_name AS nguoi_tao,
       pt.full_name AS khach, pt.phone_primary AS sdt,
       EXISTS (SELECT 1 FROM public.phieu_kho h WHERE h.hoan_tac_cua = pk.id)
           AS da_hoan_tac,
       coalesce((SELECT sum(t.so_tien) FROM public.tien_hoan_thuoc t
                  WHERE t.phieu_kho_id = pk.id), 0) AS tong_tien,
       coalesce((
           SELECT jsonb_agg(jsonb_build_object(
                      'drug_return_id', r.id, 'ten', coalesce(c.name_base, c.name_raw),
                      'bien_the', c.variant, 'lo', b.batch_code, 'don_vi', b.unit,
                      'so_luong', r.returned_qty, 'tien', t.so_tien,
                      'visit_id', r.visit_id, 'giao_luc', x.performed_at)
                  ORDER BY c.name_base, b.batch_code)
             FROM public.drug_return r
             JOIN public.drug_batch b
               ON b.id = r.drug_batch_id AND b.clinic_id = r.clinic_id
             JOIN public.inventory_txn x
               ON x.id = r.original_dispense_txn_id AND x.clinic_id = r.clinic_id
             LEFT JOIN public.drug_catalog c ON c.id = b.drug_catalog_id
             LEFT JOIN public.tien_hoan_thuoc t
               ON t.drug_return_id = r.id AND t.phieu_kho_id = r.phieu_kho_id
              AND t.clinic_id = r.clinic_id
            WHERE r.clinic_id = pk.clinic_id
              AND r.phieu_kho_id = coalesce(pk.hoan_tac_cua, pk.id)
       ), '[]'::jsonb) AS dong
  FROM public.phieu_kho pk
  LEFT JOIN public.staff s ON s.id = pk.tao_boi
  LEFT JOIN public.patient pt
    ON pt.clinic_id = pk.clinic_id AND pt.clinic_patient_id = pk.clinic_patient_id
 WHERE pk.clinic_id = $1::uuid AND pk.loai = 'HOAN'
"""


async def danh_sach_phieu_hoan(
    pool: asyncpg.Pool, *, identity: StaffIdentity
) -> list[dict[str, Any]]:
    """100 phiếu hoàn thuốc gần nhất của cơ sở (gồm phiếu hoàn tác) — nút gạt "Khách
    trả thuốc" ở "Phiếu nhập đã lưu"."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            _SQL_PHIEU
            + " AND pk.location_id = $2::uuid ORDER BY pk.tao_luc DESC LIMIT 100",
            identity.clinic_id,
            identity.location_id,
        )
    canh_bao_neu_day("khach_tra.phieu", len(rows), 100, clinic_id=identity.clinic_id)
    return [_phieu(r) for r in rows]


async def phieu_hoan_cua_khach(
    pool: asyncpg.Pool, *, identity: StaffIdentity, clinic_patient_id: str
) -> list[dict[str, Any]]:
    """Phiếu hoàn thuốc của một khách (mới nhất trước) — dòng bấm-ra-phiếu-in ở màn
    Danh sách bệnh nhân (Tuyền 03/12). Chỉ phiếu gốc; phiếu đã hoàn tác vẫn hiện,
    kèm cờ `da_hoan_tac`, để xem lại lịch sử."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            _SQL_PHIEU + " AND pk.hoan_tac_cua IS NULL"
            " AND pk.clinic_patient_id = $2::uuid ORDER BY pk.tao_luc DESC LIMIT 50",
            identity.clinic_id,
            clinic_patient_id,
        )
    canh_bao_neu_day(
        "khach_tra.phieu_khach", len(rows), 50, clinic_id=identity.clinic_id
    )
    return [_phieu(r) for r in rows]


async def phieu_hoan_de_in(
    pool: asyncpg.Pool,
    *,
    identity: StaffIdentity,
    phieu_id: str | None = None,
    visit_id: str | None = None,
) -> list[dict[str, Any]]:
    """Phiếu hoàn thuốc để in: một phiếu (nút 🖨 trong popup), hoặc mọi phiếu CÒN HIỆU
    LỰC có thuốc của một lượt khám (nút "Phiếu hoàn thuốc" ở màn Khách hàng)."""
    if bool(phieu_id) == bool(visit_id):
        raise ValidationError("Chọn một phiếu hoặc một lượt khám.")
    async with pool.acquire() as conn:
        if phieu_id:
            rows = await conn.fetch(
                _SQL_PHIEU + " AND pk.id = $2::uuid", identity.clinic_id, phieu_id
            )
        else:
            rows = await conn.fetch(
                _SQL_PHIEU + " AND pk.hoan_tac_cua IS NULL"
                " AND NOT EXISTS (SELECT 1 FROM public.phieu_kho h"
                " WHERE h.hoan_tac_cua = pk.id)"
                " AND EXISTS (SELECT 1 FROM public.drug_return r"
                " WHERE r.phieu_kho_id = pk.id AND r.visit_id = $2::uuid)"
                " ORDER BY pk.tao_luc",
                identity.clinic_id,
                visit_id,
            )
    if not rows:
        raise NotFoundError("Không có phiếu hoàn thuốc nào.")
    return [_phieu(r) for r in rows]


def _phieu(r: asyncpg.Record) -> dict[str, Any]:
    return {**dict(r), "dong": json.loads(r["dong"])}
