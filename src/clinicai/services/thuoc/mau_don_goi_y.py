"""Mẫu đơn gợi ý ở màn kê đơn (Tuyền 09/12/2026).

Trên khối Đơn thuốc của một lượt, người kê (bác sĩ / TKYK) thấy tối đa BỐN mẫu:

* **Đơn gần nhất của khách** — đơn bác sĩ kê ở lượt trước gần nhất của chính
  khách này (không tính lượt đang mở). Lượt gần nhất không còn thuốc nào kê được
  hôm nay thì lùi về lượt trước đó (tối đa `SO_LUOT_CU_XET` lượt).
* **Ba đơn hay dùng nhất của phòng khám** — "một đơn" = BỘ thuốc của một lượt
  (cùng các thuốc, không kể số lượng / cách dùng). Đếm số lượt có đúng bộ đó trong
  `SO_NGAY_PHO_BIEN` ngày gần đây (tính theo ngày của LƯỢT); bằng số thì bộ dùng gần
  hơn đứng trước. Mẫu lấy số lượng / cách dùng của LẦN KÊ GẦN NHẤT có bộ đó — nhưng
  KHÔNG mang ô Lưu ý (chữ tự do, có thể là chuyện riêng của khách khác).

Chọn một mẫu = thêm các dòng của mẫu vào đơn đang mở, rồi sửa tiếp như kê tay;
lưu vẫn đi đúng đường `luu_don_thuoc` (máy chủ kiểm lại mọi luật lúc lưu).

Dòng thuốc nào hôm nay KHÔNG kê được ở cơ sở của lượt (`ke_con_hang.thuoc_da_co_lo`
— cùng hàm lúc lưu chặn) hoặc chưa gắn thuốc kho thì bị bỏ khỏi mẫu, mẫu báo số dòng
đã bỏ (`so_dong_bo`). Mẫu trùng BỘ thuốc với mẫu đã hiện thì bỏ, lấy bộ kế tiếp.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.services.don_vi_thuoc import BangDonVi, doc_bang
from clinicai.services.phieu_kham_service import KiemQuyen, kiem_quyen_core
from clinicai.services.thuoc import gia_dong as gd
from clinicai.services.thuoc.cach_dung_db import ct_ra
from clinicai.services.thuoc.ke_con_hang import thuoc_da_co_lo

SO_NGAY_PHO_BIEN = 90
SO_MAU_PHO_BIEN = 3
SO_LUOT_CU_XET = 3

# Lượt cũ của chính khách có đơn bác sĩ kê, mới nhất trước (theo lúc check-in).
_SQL_GAN_NHAT = """
SELECT p.visit_id::text AS visit_id,
       to_char(coalesce(v.checked_in_at, min(p.created_at))
               AT TIME ZONE 'Asia/Ho_Chi_Minh', 'DD/MM/YYYY') AS ngay
  FROM prescription p
  JOIN visit v ON v.visit_id = p.visit_id AND v.clinic_id = p.clinic_id
 WHERE p.clinic_id = $1::uuid AND p.removed_at IS NULL AND p.nguon = 'BAC_SI'
   AND p.visit_id <> $2::uuid
   AND v.clinic_patient_id = (SELECT clinic_patient_id FROM visit
                               WHERE clinic_id = $1::uuid AND visit_id = $2::uuid)
 GROUP BY p.visit_id, v.checked_in_at
 ORDER BY coalesce(v.checked_in_at, min(p.created_at)) DESC
 LIMIT $3::int
"""

# Bộ thuốc của từng lượt trong N ngày (theo ngày LƯỢT) → đếm số lượt theo bộ. Lượt
# có dòng chưa gắn thuốc kho không vào đếm (không biết bộ thật là gì).
_SQL_PHO_BIEN = """
WITH don AS (
  SELECT p.visit_id, coalesce(v.checked_in_at, max(p.created_at)) AS luc,
         array_agg(DISTINCT p.drug_catalog_id::text
                   ORDER BY p.drug_catalog_id::text) AS bo,
         bool_and(p.drug_catalog_id IS NOT NULL) AS du_ma
    FROM prescription p
    JOIN visit v ON v.visit_id = p.visit_id AND v.clinic_id = p.clinic_id
   WHERE p.clinic_id = $1::uuid AND p.removed_at IS NULL AND p.nguon = 'BAC_SI'
     AND p.visit_id <> $2::uuid
     AND coalesce(v.checked_in_at, v.created_at)
         >= now() - make_interval(days => $3::int)
   GROUP BY p.visit_id, v.checked_in_at
)
SELECT count(*)::int AS so_lan,
       (array_agg(visit_id::text ORDER BY luc DESC))[1] AS visit_id
  FROM don
 WHERE du_ma
 GROUP BY bo
 ORDER BY count(*) DESC, max(luc) DESC
 LIMIT $4::int
"""

_SQL_DONG = """
SELECT p.visit_id::text AS visit_id, p.drug_catalog_id::text AS drug_catalog_id,
       p.drug_name_raw, p.quantity, p.dosage_instructions, p.caution, p.cach_dung_ct
  FROM prescription p
 WHERE p.clinic_id = $1::uuid AND p.removed_at IS NULL AND p.nguon = 'BAC_SI'
   AND p.visit_id = ANY($2::uuid[])
 ORDER BY p.created_at, p.id
"""


def _lap_mau(
    tat_ca: Sequence[Mapping[str, Any]],
    *,
    ke_duoc: set[str],
    bang: Mapping[str, BangDonVi],
    giu_luu_y: bool,
) -> tuple[frozenset[str], list[dict[str, Any]]]:
    """Dòng của một lượt → (bộ thuốc, dòng mẫu) chỉ gồm thuốc kê được hôm nay."""
    dong = [
        {
            "drug_catalog_id": str(d["drug_catalog_id"]),
            "drug_name_raw": d.get("drug_name_raw"),
            "quantity": d.get("quantity"),
            "dosage_instructions": d.get("dosage_instructions"),
            "caution": d.get("caution") if giu_luu_y else None,
            "cach_dung_ct": ct_ra(d.get("cach_dung_ct")),
            "dvt_kho": gd.don_vi_ke_cua(bang, str(d["drug_catalog_id"])),
        }
        for d in tat_ca
        if d.get("drug_catalog_id") and str(d["drug_catalog_id"]) in ke_duoc
    ]
    return frozenset(str(d["drug_catalog_id"]) for d in dong), dong


def dung_mau(
    *,
    gan_nhat: Sequence[Mapping[str, Any]],
    pho_bien: Sequence[Mapping[str, Any]],
    dong_theo_luot: Mapping[str, list[dict[str, Any]]],
    ke_duoc: set[str],
    bang: Mapping[str, BangDonVi],
) -> list[dict[str, Any]]:
    """Hàm thuần: ≤1 mẫu "gần nhất" (lượt đầu tiên còn dòng kê được) + ≤3 mẫu
    "hay dùng" khác bộ nhau. Mẫu không còn dòng nào kê được thì không hiện."""
    ra: list[dict[str, Any]] = []
    da_hien: set[frozenset[str]] = set()

    def them(r: Mapping[str, Any], giu_luu_y: bool, **mau: Any) -> bool:
        tat_ca = dong_theo_luot.get(str(r["visit_id"]), [])
        bo, dong = _lap_mau(tat_ca, ke_duoc=ke_duoc, bang=bang, giu_luu_y=giu_luu_y)
        if not dong or bo in da_hien:
            return False
        da_hien.add(bo)
        ra.append({**mau, "dong": dong, "so_dong_bo": len(tat_ca) - len(dong)})
        return True

    for r in gan_nhat:
        if them(
            r,
            True,
            ma="gan_nhat",
            loai="gan_nhat",
            tieu_de="Đơn gần nhất",
            ngay=r.get("ngay"),
            so_lan=None,
        ):
            break
    i = 0
    for r in pho_bien:
        if i == SO_MAU_PHO_BIEN:
            break
        if them(
            r,
            False,
            ma=f"pho_bien_{i + 1}",
            loai="pho_bien",
            tieu_de=f"Phổ biến {i + 1}",
            ngay=None,
            so_lan=int(r["so_lan"]),
        ):
            i += 1
    # Chọn "gần nhất" TRƯỚC (bộ hay dùng trùng nó thì bỏ), nhưng hiện SAU: hàng nút
    # theo thứ tự Tuyền chốt 09/12 — Phổ biến 1 · 2 · 3 · Đơn gần nhất.
    return [m for m in ra if m["loai"] == "pho_bien"] + [
        m for m in ra if m["loai"] == "gan_nhat"
    ]


async def mau_don_goi_y(
    pool: asyncpg.Pool,
    *,
    visit_id: str,
    identity: StaffIdentity,
    kiem_quyen: KiemQuyen = kiem_quyen_core,
) -> dict[str, Any]:
    """Một dòng gọi từ router `phieu_kham` — cùng quyền đọc phiếu."""
    cid = identity.clinic_id
    async with pool.acquire() as conn:
        await kiem_quyen(conn, identity, "doc_phieu")
        gan_nhat = [
            dict(r)
            for r in await conn.fetch(_SQL_GAN_NHAT, cid, visit_id, SO_LUOT_CU_XET)
        ]
        # Lấy dư: bộ trùng / rỗng sau khi bỏ dòng thì `dung_mau` bỏ qua.
        pho_bien = [
            dict(r)
            for r in await conn.fetch(
                _SQL_PHO_BIEN, cid, visit_id, SO_NGAY_PHO_BIEN, SO_MAU_PHO_BIEN + 3
            )
        ]
        luot = sorted({r["visit_id"] for r in gan_nhat + pho_bien})
        dong: dict[str, list[dict[str, Any]]] = {}
        for r in await conn.fetch(_SQL_DONG, cid, luot):
            dong.setdefault(r["visit_id"], []).append(dict(r))
        ma_thuoc = (d["drug_catalog_id"] for ds in dong.values() for d in ds)
        thuoc = sorted({str(m) for m in ma_thuoc if m})
        ke_duoc = await thuoc_da_co_lo(conn, cid, visit_id, thuoc)
        bang = await doc_bang(conn, cid, thuoc)
    return {
        "so_ngay": SO_NGAY_PHO_BIEN,
        "mau": dung_mau(
            gan_nhat=gan_nhat,
            pho_bien=pho_bien,
            dong_theo_luot=dong,
            ke_duoc=ke_duoc,
            bang=bang,
        ),
    }


__all__ = [
    "SO_LUOT_CU_XET",
    "SO_MAU_PHO_BIEN",
    "SO_NGAY_PHO_BIEN",
    "dung_mau",
    "mau_don_goi_y",
]
