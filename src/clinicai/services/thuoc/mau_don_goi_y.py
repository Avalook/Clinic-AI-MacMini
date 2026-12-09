"""Mẫu đơn gợi ý ở màn kê đơn (Tuyền 09/12/2026).

Trên khối Đơn thuốc của một lượt, người kê (bác sĩ / TKYK) thấy tối đa BỐN mẫu:

* **Đơn gần nhất của khách** — đơn bác sĩ kê ở lượt trước gần nhất của chính
  khách này (không tính lượt đang mở).
* **Ba đơn hay dùng nhất của phòng khám** — "một đơn" = BỘ thuốc của một lượt
  (cùng các thuốc, không kể số lượng / cách dùng). Đếm số lượt có đúng bộ đó trong
  `SO_NGAY_PHO_BIEN` ngày gần đây; bằng số thì bộ dùng gần hơn đứng trước. Mẫu lấy
  số lượng / cách dùng của LẦN KÊ GẦN NHẤT có bộ đó.

Chọn một mẫu = thêm các dòng của mẫu vào đơn đang mở, rồi sửa tiếp như kê tay;
lưu vẫn đi đúng đường `luu_don_thuoc` (máy chủ kiểm lại mọi luật lúc lưu).

Dòng thuốc nào hôm nay KHÔNG kê được ở cơ sở của lượt (chưa có lô ở kho / quầy —
cùng câu hỏi `ke_con_hang.chan_ke_chua_co_lo`) hoặc chưa gắn thuốc kho thì bị bỏ
khỏi mẫu, mẫu báo số dòng đã bỏ (`so_dong_bo`).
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
from clinicai.services.vat_tu_trung_ma import thuoc_la_vat_tu

SO_NGAY_PHO_BIEN = 90
SO_MAU_PHO_BIEN = 3

# Đơn bác sĩ kê (không tính dòng quầy bán lẻ), còn hiệu lực.
_DON = "p.clinic_id = $1::uuid AND p.removed_at IS NULL AND p.nguon = 'BAC_SI'"

_SQL_GAN_NHAT = f"""
SELECT p.visit_id::text AS visit_id,
       to_char(max(p.created_at) AT TIME ZONE 'Asia/Ho_Chi_Minh', 'DD/MM/YYYY') AS ngay
  FROM prescription p
  JOIN visit v ON v.visit_id = p.visit_id AND v.clinic_id = p.clinic_id
 WHERE {_DON} AND p.visit_id <> $2::uuid
   AND v.clinic_patient_id = (SELECT clinic_patient_id FROM visit
                               WHERE clinic_id = $1::uuid AND visit_id = $2::uuid)
 GROUP BY p.visit_id
 ORDER BY max(p.created_at) DESC
 LIMIT 1
"""

# Bộ thuốc của từng lượt → đếm số lượt theo bộ. Lượt có dòng chưa gắn thuốc kho
# không vào đếm (không biết bộ thật là gì).
_SQL_PHO_BIEN = f"""
WITH don AS (
  SELECT p.visit_id, max(p.created_at) AS luc,
         array_agg(DISTINCT p.drug_catalog_id::text
                   ORDER BY p.drug_catalog_id::text) AS bo,
         bool_and(p.drug_catalog_id IS NOT NULL) AS du_ma
    FROM prescription p
   WHERE {_DON} AND p.visit_id <> $2::uuid
     AND p.created_at >= now() - make_interval(days => $3::int)
   GROUP BY p.visit_id
)
SELECT count(*)::int AS so_lan,
       (array_agg(visit_id::text ORDER BY luc DESC))[1] AS visit_id
  FROM don
 WHERE du_ma
 GROUP BY bo
 ORDER BY count(*) DESC, max(luc) DESC
 LIMIT $4::int
"""

_SQL_DONG = f"""
SELECT p.visit_id::text AS visit_id, p.drug_catalog_id::text AS drug_catalog_id,
       p.drug_name_raw, p.quantity, p.dosage_instructions, p.caution, p.cach_dung_ct
  FROM prescription p
 WHERE {_DON} AND p.visit_id = ANY($2::uuid[])
 ORDER BY p.created_at, p.id
"""

# Thuốc đã có lô (kể cả lô về 0) ở cơ sở của lượt — cơ sở không rõ thì không chặn.
_SQL_CO_LO = """
SELECT d::text AS id
  FROM unnest($3::uuid[]) AS d
 WHERE public.co_so_cua_luot($1::uuid, $2::uuid) IS NULL
    OR EXISTS (SELECT 1 FROM public.drug_batch b
                WHERE b.clinic_id = $1::uuid AND b.drug_catalog_id = d
                  AND b.location_id = public.co_so_cua_luot($1::uuid, $2::uuid))
"""


def dung_mau(
    *,
    gan_nhat: Mapping[str, Any] | None,
    pho_bien: Sequence[Mapping[str, Any]],
    dong_theo_luot: Mapping[str, list[dict[str, Any]]],
    ke_duoc: set[str],
    bang: Mapping[str, BangDonVi],
) -> list[dict[str, Any]]:
    """Hàm thuần: ghép mẫu từ lượt mẫu + dòng của lượt, bỏ dòng không kê được.

    Mẫu không còn dòng nào kê được thì không hiện. Mẫu "hay dùng" trùng BỘ thuốc
    với mẫu đã hiện (vd đúng bằng đơn gần nhất của khách) thì bỏ, lấy bộ kế tiếp —
    bốn ô là bốn lựa chọn khác nhau. Tối đa `SO_MAU_PHO_BIEN` mẫu "hay dùng"."""
    da_hien: set[frozenset[str]] = set()

    def mau(ma: str, loai: str, tieu_de: str, visit_id: str, **them: Any) -> bool:
        tat_ca = dong_theo_luot.get(visit_id, [])
        dong = [
            {
                **d,
                "cach_dung_ct": ct_ra(d.get("cach_dung_ct")),
                "dvt_kho": gd.don_vi_ke_cua(bang, d.get("drug_catalog_id")),
            }
            for d in tat_ca
            if d.get("drug_catalog_id") and str(d["drug_catalog_id"]) in ke_duoc
        ]
        bo = frozenset(str(d["drug_catalog_id"]) for d in dong)
        if not dong or bo in da_hien:
            return False
        da_hien.add(bo)
        ra.append(
            {
                "ma": ma,
                "loai": loai,
                "tieu_de": tieu_de,
                "dong": [{k: v for k, v in d.items() if k != "visit_id"} for d in dong],
                "so_dong_bo": len(tat_ca) - len(dong),
                **them,
            }
        )
        return True

    ra: list[dict[str, Any]] = []
    if gan_nhat is not None:
        mau(
            "gan_nhat",
            "gan_nhat",
            "Đơn gần nhất của khách",
            str(gan_nhat["visit_id"]),
            ngay=gan_nhat.get("ngay"),
            so_lan=None,
        )
    i = 0
    for r in pho_bien:
        if i == SO_MAU_PHO_BIEN:
            break
        if mau(
            f"pho_bien_{i + 1}",
            "pho_bien",
            f"Đơn hay dùng #{i + 1}",
            str(r["visit_id"]),
            ngay=None,
            so_lan=int(r["so_lan"]),
        ):
            i += 1
    return ra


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
        gan_nhat = await conn.fetchrow(_SQL_GAN_NHAT, cid, visit_id)
        pho_bien = await conn.fetch(
            # Lấy dư: bộ trùng đơn gần nhất / rỗng sau khi bỏ dòng bị bỏ qua.
            _SQL_PHO_BIEN,
            cid,
            visit_id,
            SO_NGAY_PHO_BIEN,
            SO_MAU_PHO_BIEN + 3,
        )
        luot = [r["visit_id"] for r in pho_bien]
        if gan_nhat is not None:
            luot.append(gan_nhat["visit_id"])
        dong: dict[str, list[dict[str, Any]]] = {}
        for r in await conn.fetch(_SQL_DONG, cid, sorted(set(luot))):
            dong.setdefault(r["visit_id"], []).append(dict(r))
        ma_thuoc = (d["drug_catalog_id"] for ds in dong.values() for d in ds)
        thuoc = sorted({str(m) for m in ma_thuoc if m})
        ke_duoc = {
            r["id"] for r in await conn.fetch(_SQL_CO_LO, cid, visit_id, thuoc)
        } | await thuoc_la_vat_tu(conn, cid, thuoc)
        bang = await doc_bang(conn, cid, thuoc)
    return {
        "so_ngay": SO_NGAY_PHO_BIEN,
        "mau": dung_mau(
            gan_nhat=dict(gan_nhat) if gan_nhat else None,
            pho_bien=[dict(r) for r in pho_bien],
            dong_theo_luot=dong,
            ke_duoc=ke_duoc,
            bang=bang,
        ),
    }


__all__ = ["SO_MAU_PHO_BIEN", "SO_NGAY_PHO_BIEN", "dung_mau", "mau_don_goi_y"]
