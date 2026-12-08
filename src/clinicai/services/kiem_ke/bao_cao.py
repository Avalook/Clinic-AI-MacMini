"""Số kiểm kê cho cột "Kiểm kê" của báo cáo hàng hoá: phiếu cũ (đầu / cuối ca) và
lần kiểm kê mới, ghép theo từng thuốc. Một câu hỏi — một hàm: `kiem_trong_khoang`."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import asyncpg

#: Phiếu đầu / cuối ca cũ: DAU sớm nhất, CUOI muộn nhất mỗi cơ sở (như trước 08/12).
_CU_SQL = """
    WITH ch AS (
        SELECT k.id, k.location_id, k.loai, k.ngay, k.ca,
               row_number() OVER (
                   PARTITION BY k.location_id, k.loai
                   ORDER BY CASE WHEN k.loai = 'DAU' THEN 1 ELSE -1 END
                            * (k.ngay - date '2020-01-01') * 10
                            + CASE WHEN k.loai = 'DAU' THEN 1 ELSE -1 END
                            * (CASE k.ca WHEN 'SANG' THEN 1 WHEN 'CHIEU' THEN 2
                                         ELSE 3 END)) AS thu_tu
          FROM public.kiem_ke_ca k
         WHERE k.clinic_id = $1::uuid AND k.trang_thai = 'CHOT'
           AND k.loai IN ('DAU', 'CUOI')
           AND NOT EXISTS (SELECT 1 FROM public.kiem_ke_ca n
               WHERE n.phieu_truoc_id = k.id AND n.trang_thai = 'CHOT')
           AND k.ngay BETWEEN $3 AND $4
           AND ($2::uuid IS NULL OR k.location_id = $2::uuid)
           AND ($5::text IS NULL OR k.ca = $5)
    )
    SELECT ch.location_id::text AS location_id,
           d.drug_catalog_id::text AS drug_catalog_id, d.don_vi,
           ch.loai, d.dem, d.lech, ch.id::text AS phieu_id
      FROM ch
      JOIN public.kiem_ke_ca_dong d
        ON d.kiem_ke_ca_id = ch.id AND d.clinic_id = $1::uuid
     WHERE ch.thu_tu = 1
"""

#: Lần kiểm kê đã chốt: mỗi lần lấy bản chốt MỚI NHẤT của chuỗi bản sửa, xếp theo
#: (ngày, giờ chốt của lần gốc) — bản sửa không đổi thứ tự của lần.
_LAN_SQL = """
    WITH RECURSIVE chuoi AS (
        SELECT k.id AS goc, k.id, k.location_id, k.ngay, k.chot_luc AS goc_luc,
               1 AS bac
          FROM public.kiem_ke_ca k
         WHERE k.clinic_id = $1::uuid AND k.loai = 'KIEM_KE'
           AND k.phieu_truoc_id IS NULL AND k.trang_thai = 'CHOT'
           AND k.ngay BETWEEN $3 AND $4
           AND ($2::uuid IS NULL OR k.location_id = $2::uuid)
           AND ($5::text IS NULL OR k.ca = $5)
        UNION ALL
        SELECT c.goc, n.id, c.location_id, c.ngay, c.goc_luc, c.bac + 1
          FROM chuoi c
          JOIN public.kiem_ke_ca n ON n.phieu_truoc_id = c.id
         WHERE n.trang_thai = 'CHOT'
    ), moi_nhat AS (
        SELECT DISTINCT ON (goc) id, location_id, ngay, goc_luc
          FROM chuoi ORDER BY goc, bac DESC
    )
    SELECT m.location_id::text AS location_id,
           d.drug_catalog_id::text AS drug_catalog_id, d.don_vi,
           d.dem, d.lech, m.id::text AS phieu_id, m.ngay, m.goc_luc
      FROM moi_nhat m
      JOIN public.kiem_ke_ca_dong d
        ON d.kiem_ke_ca_id = m.id AND d.clinic_id = $1::uuid
"""


def _cong(a: Decimal | None, b: Decimal | None) -> Decimal | None:
    return b if a is None else a if b is None else a + b


def _muon_nhat(
    lan: list[dict[str, Any]],
) -> dict[tuple[str, str, str], dict[str, Any]]:
    """Theo từng (cơ sở, thuốc, đơn vị): lần chốt muộn nhất (ngày, giờ chốt lần gốc)."""
    nhom: dict[tuple[str, str, str], dict[str, Any]] = {}
    for r in sorted(lan, key=lambda r: (r["ngay"], r["goc_luc"])):
        nhom[(r["location_id"], r["drug_catalog_id"], r["don_vi"])] = r
    return nhom


def chon_dau_cuoi(
    cu: list[dict[str, Any]],
    lan: list[dict[str, Any]],
    truoc: list[dict[str, Any]] | None = None,
    tu_ngay: date | None = None,
) -> dict[tuple[str, str, str], dict[str, Any]]:
    """Ghép số kiểm thành khoá (thuốc, đơn vị, 'DAU'|'CUOI'), cộng các cơ sở. Thuần.

    Theo TỪNG (cơ sở, thuốc, đơn vị) — Tuyền 08/12: CUỐI = lần chốt muộn nhất trong
    khoảng (★). ĐẦU: ngày đầu khoảng có ≥ 2 lần (bấm "Kiểm kê cuối ngày") thì lần
    sớm nhất ngày đó; không thì lần chốt muộn nhất TRƯỚC khoảng (`truoc` — "tồn đầu
    kỳ = tồn cuối kỳ trước"), không có nữa thì phiếu DAU cũ. Một lần/ngày KHÔNG vừa
    đầu vừa cuối. Số lần mới đánh dấu ``theo_lan`` — lệch là lệch TẠI LÚC ĐẾM."""
    chon: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for r in cu:
        chon[(r["location_id"], r["drug_catalog_id"], r["don_vi"], r["loai"])] = r
    for (cs, thuoc, dv), r in _muon_nhat(truoc or []).items():
        chon[(cs, thuoc, dv, "DAU")] = {**r, "theo_lan": True}
    dau_ngay: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for r in sorted(lan, key=lambda r: r["goc_luc"]):
        if r["ngay"] == tu_ngay:
            k = (r["location_id"], r["drug_catalog_id"], r["don_vi"])
            dau_ngay.setdefault(k, []).append(r)
    for (cs, thuoc, dv), ds in dau_ngay.items():
        if len(ds) >= 2:
            chon[(cs, thuoc, dv, "DAU")] = {**ds[0], "theo_lan": True}
    for (cs, thuoc, dv), r in _muon_nhat(lan).items():
        chon[(cs, thuoc, dv, "CUOI")] = {**r, "theo_lan": True}
    kq: dict[tuple[str, str, str], dict[str, Any]] = {}
    for (_cs, thuoc, dv, loai), r in sorted(chon.items()):
        k = kq.get((thuoc, dv, loai))
        if k is None:
            kq[(thuoc, dv, loai)] = {
                "dem": r["dem"],
                "lech": r["lech"],
                "phieu_id": r["phieu_id"],
                "don_vi_hien": dv,
                "theo_lan": bool(r.get("theo_lan")),
            }
            continue
        k["dem"] = _cong(k["dem"], r["dem"])
        k["lech"] = _cong(k["lech"], r["lech"])
        k["phieu_id"] = min(k["phieu_id"], r["phieu_id"])
        k["theo_lan"] = k["theo_lan"] or bool(r.get("theo_lan"))
    return kq


async def kiem_trong_khoang(
    conn: asyncpg.Connection,
    *,
    clinic_id: str,
    location_id: str | None,
    tu_ngay: date,
    den_ngay: date,
    ca: str | None = None,
) -> dict[tuple[str, str, str], dict[str, Any]]:
    """Số đếm ĐÃ CHỐT, khoá (thuốc, đơn vị, 'DAU'|'CUOI'): cuối trong [tu_ngay,
    den_ngay], đầu = lần chốt cuối cùng trong 31 ngày trước tu_ngay. Thiếu khoá =
    "chưa kiểm". Lọc ca: lần kiểm kê theo ca lúc mở lần (chỉ cho số cuối)."""
    args = (clinic_id, location_id, tu_ngay, den_ngay, ca)
    cu = [dict(r) for r in await conn.fetch(_CU_SQL, *args)]
    lan = [dict(r) for r in await conn.fetch(_LAN_SQL, *args)]
    truoc = await conn.fetch(
        _LAN_SQL,
        clinic_id,
        location_id,
        tu_ngay - timedelta(days=31),
        tu_ngay - timedelta(days=1),
        None,
    )
    return chon_dau_cuoi(cu, lan, [dict(r) for r in truoc], tu_ngay)
