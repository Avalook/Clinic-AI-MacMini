"""Hoá đơn THUỐC của lượt — tách khỏi `bill_service` (đã quá trần) ngày 30/11/2026.

Dòng CHƯA THU mà QUẦY không đủ hàng (`thuoc.het_hang`; kho còn cũng khoá — phải
chuyển kho → quầy trước, Tuyền 08/12) bị KHOÁ: không cộng
tiền, không vào ảnh chụp lần thu, không khoá cả hoá đơn (Tuyền 30/11: "chỉ khoá
dòng đó"). Dòng khoá nằm ở `HoaDon.dong_khoa`, đi vào dấu `revision` — một dòng
chuyển khoá / mở thì lần thu bấm theo số cũ bị từ chối (HOA_DON_DOI).

Dòng ĐÃ nằm trong lần thu PAID / chờ xác minh, đã giao một phần hay đã chốt thì
KHÔNG xét lại: kho về 0 sau khi khách trả không làm hoá đơn cũ đổi.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from typing import Any

import asyncpg

from clinicai.api.exceptions import ConflictError
from clinicai.services.bill_service import (
    _DA_PHU,
    CLINIC,
    THIEU_SO_LUONG,
    HoaDon,
    _dong_gia,
)
from clinicai.services.don_vi_thuoc import BangDonVi, QuyDoiDong, doc_bang
from clinicai.services.thuoc.gia_dong import gia_cac_dong
from clinicai.services.thuoc.het_hang import (
    TonThuoc,
    doc_hang_ban_duoc,
    het_o_quay,
    ly_do_khoa_dong,
    sua_so_mo_khoa,
)
from clinicai.services.vat_tu_trung_ma import thuoc_la_vat_tu

_KHONG_XET_SQL = f"""
SELECT r.id::text AS id
  FROM public.prescription r
 WHERE r.clinic_id = $1::uuid AND r.id = ANY($2::uuid[]) AND r.removed_at IS NULL
   AND (coalesce(r.dispensed_qty, 0) > 0 OR r.closed_at IS NOT NULL
        OR {_DA_PHU.format(loai="'prescription'", nguon="r.id::text")})
"""


def ghep_thuoc(visit_id: str, don: list[dict[str, Any]]) -> HoaDon:
    """Hoá đơn thuốc. Dòng từ chối / mua 0 không vào hoá đơn."""
    hd = HoaDon(visit_id=visit_id, kind="thuoc")
    for d in don:
        if d.get("refusal_reason"):
            continue
        mua = d.get("purchased_qty")
        so = mua if mua is not None else d.get("quantity_num")
        van_de: str | None = None
        if so is None:
            # Bác sĩ / điều dưỡng vội quên số lượng (C14): KHÔNG phải khoá — quầy
            # nhập tại chỗ (ô "Khách lấy thuốc nào?"). Chưa có số thì chưa có tiền:
            # dòng không cộng vào tổng cho tới khi có số.
            van_de = THIEU_SO_LUONG
            so_luong = Decimal(1)
        else:
            so_luong = Decimal(str(so))
            if so_luong == 0:
                continue
        if d.get("drug_catalog_id") is None:
            van_de = "thuốc chưa có trong danh mục giá"
        elif d.get("van_de_don_vi"):
            van_de = d["van_de_don_vi"]
        if d.get("canh_bao_don_vi"):
            hd.canh_bao.append(
                f"{(d.get('ten') or '').strip()}: {d['canh_bao_don_vi']}"
            )
        dong = _dong_gia(
            source_type="prescription",
            source_id=str(d["id"]),
            ten=(d.get("ten") or "").strip(),
            so_luong=so_luong,
            don_vi=d.get("unit"),
            gia=[Decimal(str(g)) for g in d.get("gia") or []],
            ben_thu=CLINIC,
            drug_catalog_id=(
                str(d["drug_catalog_id"]) if d.get("drug_catalog_id") else None
            ),
            van_de=van_de,
            he_so=d.get("he_so"),
        )
        if d.get("ly_do_khoa"):
            # Hết hàng thắng mọi vấn đề khác của dòng: không bán được thì không
            # khoá cả hoá đơn vì nó.
            khoa = replace(
                dong,
                van_de=None,
                ly_do_khoa=d["ly_do_khoa"],
                sua_so_mo_khoa=bool(d.get("sua_so_mo_khoa")),
                het_hang=bool(d.get("het_hang")),
            )
            hd.dong_khoa.append(replace(khoa, thanh_tien=None))
            continue
        if so is None:
            dong = replace(dong, thanh_tien=None)
        hd.dong.append(dong)
    return hd


async def hoa_don_thuoc_lo(
    conn: asyncpg.Connection, *, clinic_id: str, visit_ids: Sequence[str]
) -> dict[str, HoaDon]:
    """Hoá đơn THUỐC của nhiều lượt — vài câu SQL cho cả danh sách (bảng quầy
    thuốc, 29/10/2026). Một lượt (lần thu) gọi lại đúng hàm này."""
    vids = list(dict.fromkeys(str(v) for v in visit_ids))
    if not vids:
        return {}
    don = await conn.fetch(
        """
        SELECT r.visit_id::text AS visit_id,
               r.id::text AS id, r.drug_name_raw, r.quantity_num, r.purchased_qty,
               r.unit, r.refusal_reason, r.drug_catalog_id::text AS drug_catalog_id,
               c.name_base, c.name_raw, c.unit_price AS gia_danh_muc
          FROM public.prescription r
          LEFT JOIN public.drug_catalog c
            ON c.id = r.drug_catalog_id AND c.clinic_id = r.clinic_id
         WHERE r.clinic_id = $1::uuid AND r.visit_id = ANY($2::uuid[])
           -- CP6: hoá đơn MỚI chỉ gồm đơn hiện hành. Ảnh chụp của lần thu cũ
           -- (payment_bill_line) vẫn trỏ dòng lịch sử — không mất.
           AND r.removed_at IS NULL
         ORDER BY r.created_at, r.id
        """,
        clinic_id,
        vids,
    )
    dong: dict[str, list[dict[str, Any]]] = {v: [] for v in vids}
    # Giá + đơn vị của dòng: MỘT hàm chung với màn quầy và màn kê (`thuoc.gia_dong`).
    for d, gd in zip(don, await gia_cac_dong(conn, clinic_id, don), strict=True):
        dong[d["visit_id"]].append(
            {
                "id": d["id"],
                "visit_id": d["visit_id"],
                "ten": d["drug_name_raw"],
                "quantity_num": d["quantity_num"],
                "purchased_qty": d["purchased_qty"],
                # Trống = đơn vị mẹ (chưa khai mẹ thì vẫn trống như cũ).
                "unit": d["unit"] or gd.don_vi or d["unit"],
                "refusal_reason": d["refusal_reason"],
                "drug_catalog_id": d["drug_catalog_id"],
                "gia": list(gd.gia),
                "he_so": gd.he_so,
                "van_de_don_vi": gd.van_de,
                "canh_bao_don_vi": gd.canh_bao,
            }
        )
    tat_ca = [x for v in vids for x in dong[v]]
    khoa = await ly_do_khoa_cac_dong(conn, clinic_id, tat_ca)
    for x in tat_ca:
        x["ly_do_khoa"], x["sua_so_mo_khoa"], x["het_hang"] = khoa.get(
            x["id"], (None, False, False)
        )
    return {v: ghep_thuoc(v, dong[v]) for v in vids}


def _so_ban(d: Mapping[str, Any]) -> Decimal | None:
    so = d.get("purchased_qty")
    so = so if so is not None else d.get("quantity_num")
    return Decimal(str(so)) if so is not None else None


async def ly_do_khoa_cac_dong(
    conn: asyncpg.Connection, clinic_id: str, dong: Sequence[Mapping[str, Any]]
) -> dict[str, tuple[str, bool, bool]]:
    """{id dòng: (lý do khoá, sửa số mở được, hết ở quầy)} — dòng CHƯA THU mà QUẦY
    không đủ số khách lấy (kho còn cũng khoá, Tuyền 08/12). Cờ thứ hai:
    `het_hang.sua_so_mo_khoa` ("Chỉ còn N"). Cờ thứ ba: quầy không còn gì bán được
    (`het_hang.het_o_quay`) — quầy hiện ô tick BỎ (03/12).

    Cả danh sách lượt dùng chung vài câu SQL (bảng quầy). Nhiều dòng cùng thuốc trong
    MỘT lượt: dòng trước giữ hàng trước, dòng sau chỉ thấy phần còn lại."""
    xet = [
        d
        for d in dong
        if d.get("drug_catalog_id")
        and not d.get("refusal_reason")
        and (_so_ban(d) or 0) > 0
    ]
    if not xet:
        return {}
    bo = {
        r["id"]
        for r in await conn.fetch(_KHONG_XET_SQL, clinic_id, [d["id"] for d in xet])
    }
    vat_tu = await thuoc_la_vat_tu(conn, clinic_id, [d["drug_catalog_id"] for d in xet])
    xet = [d for d in xet if d["id"] not in bo and d["drug_catalog_id"] not in vat_tu]
    if not xet:
        return {}
    co_so = {
        r["v"]: r["co_so"]
        for r in await conn.fetch(
            "SELECT x.v::text AS v, public.co_so_cua_luot($1::uuid, x.v)::text"
            " AS co_so FROM unnest($2::uuid[]) AS x(v)",
            clinic_id,
            sorted({d["visit_id"] for d in xet}),
        )
    }
    ton = await doc_hang_ban_duoc(
        conn, clinic_id, [(co_so.get(d["visit_id"]), d["drug_catalog_id"]) for d in xet]
    )
    bang = await doc_bang(conn, clinic_id, [d["drug_catalog_id"] for d in xet])
    ra: dict[str, tuple[str, bool, bool]] = {}
    da_lay: dict[tuple[str, str], list[tuple[Decimal, str | None]]] = {}
    for d in xet:
        thuoc = d["drug_catalog_id"]
        b = bang.get(thuoc, BangDonVi())
        # Trống = mẹ, chưa khai mẹ thì gốc — y như lúc giao (`don_vi_ke_mac_dinh`).
        dv = b.don_vi_dong(d.get("unit")) or b.goc
        doi = QuyDoiDong(don_vi=dv, he_so_dong=d.get("he_so") or b.he_so(dv), bang=b)
        # Lượt chưa rõ cơ sở: không biết lấy ở kho nào → coi như không có hàng.
        t = ton.get((str(co_so.get(d["visit_id"])), thuoc), TonThuoc())
        truoc = da_lay.setdefault((d["visit_id"], thuoc), [])
        so = _so_ban(d) or Decimal(0)
        ly_do = ly_do_khoa_dong(t, doi, so, truoc)
        if ly_do:
            ra[d["id"]] = (
                ly_do,
                sua_so_mo_khoa(t, doi, so, truoc),
                het_o_quay(t, doi, truoc),
            )
        else:
            truoc.append((so, dv))
    return ra


#: Câu từ chối khi tích lại dòng thuốc đã hết hẳn (màn quầy nói y như vậy).
CAU_HET_HANG = "Thuốc đã hết hàng — không thu dòng này."


async def chan_tich_dong_het_hang(
    conn: asyncpg.Connection, clinic_id: str, visit_id: str, prescription_id: str
) -> None:
    """Quầy vừa tích lại (số mua về NULL, trong giao dịch của người gọi): dòng mà
    hoá đơn khoá vì HẾT HẲN → 409, giao dịch lùi. Đọc đúng hoá đơn quầy đang thấy —
    không tính "hết" lần thứ hai."""
    hd = (await hoa_don_thuoc_lo(conn, clinic_id=clinic_id, visit_ids=[visit_id]))[
        visit_id
    ]
    if any(d.source_id == prescription_id and d.het_hang for d in hd.dong_khoa):
        raise ConflictError(CAU_HET_HANG)


__all__ = [
    "CAU_HET_HANG",
    "chan_tich_dong_het_hang",
    "ghep_thuoc",
    "hoa_don_thuoc_lo",
    "ly_do_khoa_cac_dong",
]
