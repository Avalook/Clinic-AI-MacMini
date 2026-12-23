"""Báo cáo tổng hợp kho thuốc — ba bảng theo LÔ trong một khoảng ngày (08/12/2026).

* **Kho**  : Đầu · Nhập · Xuất quầy · Cuối  — các hàng lô ở KHO.
* **Quầy** : Đầu · Kho→Quầy · Xuất bán · Cuối — các hàng lô ở QUẦY.
* **Tổng** : Đầu · Nhập · Xuất (bán) · Cuối — cộng KHO + QUẦY của cùng một lô; chuyển
  nội bộ triệt tiêu nên không hiện.

Cùng nguồn với `kho_thuoc_service.xuat_nhap_ton` (đối chứng trong test):
sổ `inventory_txn` loại VẬT LÝ, tồn đầu / cuối tính
NGƯỢC từ tồn hiện tại, khoảng ngày đọc bằng `khoang_xnt` (rác → hôm nay, không ném).
Số ròng: "Xuất quầy" = chuyển ra quầy − quầy trả về kho; "Xuất bán" = giao − hoàn
tác giao.

Điều chỉnh, huỷ, khách trả (và nhập thẳng vào quầy khi cơ sở chưa tách kho/quầy)
không có cột riêng trong mẫu → gom vào "Khác", để mọi dòng luôn khớp
Đầu + Nhập/Vào − Xuất + Khác = Cuối (mỗi con số giải thích được). Màn chỉ hiện cột
"Khác" khi bảng có dòng khác 0 (`co_khac`).
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any, Iterable, Mapping

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import hom_nay_vn
from clinicai.services.kho_thuoc_service import LOAI_VAT_LY, dau_ngay_vn, khoang_xnt
from clinicai.services.thuoc.so_kho_theo_lo import SO_THEO_LO

#: Cột số của mỗi bảng, theo thứ tự hiện trên màn (mã → nhãn).
COT_BANG: dict[str, tuple[tuple[str, str], ...]] = {
    "kho": (("dau", "Đầu"), ("nhap", "Nhập"), ("xuat", "Xuất quầy"), ("cuoi", "Cuối")),
    "quay": (
        ("dau", "Đầu"),
        ("nhap", "Kho->Quầy"),
        ("xuat", "Xuất bán"),
        ("cuoi", "Cuối"),
    ),
    "tong": (
        ("dau", "Đầu"),
        ("nhap", "Nhập"),
        ("xuat", "Xuất (bán)"),
        ("cuoi", "Cuối"),
    ),
}
TEN_BANG = {"kho": "Kho", "quay": "Quầy", "tong": "Tổng"}
GOI_Y_KHAC = (
    "Điều chỉnh, huỷ, khách trả, nhập thẳng vào quầy — để Đầu + vào − ra + Khác = Cuối"
)

_SO = ("dau", "nhap", "xuat", "khac", "cuoi")


def _so_le(x: Any) -> Decimal:
    return Decimal(0) if x is None else Decimal(x)


def _dong_theo_noi(r: Mapping[str, Any], bang: str) -> dict[str, Decimal]:
    """Một hàng lô (sổ đã cộng theo loại) → năm con số của bảng `bang`.

    `khac` tính bằng phần còn lại để dòng luôn khớp; phần ấy đúng bằng điều chỉnh +
    huỷ + khách trả (+ nhập thẳng quầy) vì mọi loại sổ vật lý đã nằm trong năm nhóm.
    """
    dau, cuoi = _so_le(r["ton_dau"]), _so_le(r["ton_cuoi"])
    chuyen = _so_le(r["so_chuyen"])
    if bang == "kho":
        nhap, xuat = _so_le(r["so_nhap"]), -chuyen
    elif bang == "quay":
        nhap, xuat = chuyen, _so_le(r["so_xuat"])
    else:  # tong — chuyển nội bộ không phải nhập / xuất
        nhap, xuat = _so_le(r["so_nhap"]), _so_le(r["so_xuat"])
    return {
        "dau": dau,
        "nhap": nhap,
        "xuat": xuat,
        "khac": cuoi - dau - nhap + xuat,
        "cuoi": cuoi,
    }


def ba_bang(hang_lo: Iterable[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Hàng lô (mỗi `drug_batch` một hàng, có `noi_chua`) → ba bảng. Thuần.

    Bảng Tổng gộp hai hàng KHO / QUẦY cùng thuốc + số lô + hạn + đơn vị (hai hàng của
    một lô luôn cùng hạn; khoá có hạn để hai lô số lô rỗng khác hạn không dồn một dòng).
    Lô đã về 0 vẫn có dòng (phòng khám báo 23/12): ẩn đi thì không phân biệt được
    thuốc hết với thuốc bị xoá.
    """
    ra: dict[str, dict[tuple[str, ...], dict[str, Any]]] = {
        "kho": {},
        "quay": {},
        "tong": {},
    }
    for r in hang_lo:
        noi = "kho" if r["noi_chua"] == "KHO" else "quay"
        don_vi = (r["don_vi"] or "").strip().lower()
        han = str(r["han_dung"] or "")
        khoa = (str(r["drug_catalog_id"]), r["so_lo"] or "", han, don_vi)
        for bang in (noi, "tong"):
            so = _dong_theo_noi(r, bang)
            dong = ra[bang].get(khoa)
            if dong is None:
                ra[bang][khoa] = {
                    "drug_catalog_id": str(r["drug_catalog_id"]),
                    "ten": r["ten"],
                    "so_lo": r["so_lo"],
                    "han_dung": r["han_dung"],
                    "don_vi": r["don_vi"],
                    **so,
                }
            else:
                for k in _SO:
                    dong[k] += so[k]
    return {bang: sorted(dong.values(), key=_thu_tu) for bang, dong in ra.items()}


def _thu_tu(d: Mapping[str, Any]) -> tuple[Any, ...]:
    """Tên thuốc A→Z, rồi hạn sớm trước (không hạn xếp cuối), rồi số lô."""
    han = d["han_dung"]
    return (d["ten"].lower(), han is None, han or "", d["so_lo"] or "")


async def bao_cao_tong_hop(
    pool: asyncpg.Pool, *, identity: StaffIdentity, tu: Any, den: Any
) -> dict[str, Any]:
    """Ba bảng Kho / Quầy / Tổng theo lô trong [tu, den] (ngày VN, gồm hai đầu),
    chỉ kho của cơ sở đang làm."""
    a, b = khoang_xnt(tu, den, hom_nay_vn())
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            WITH {SO_THEO_LO}
            SELECT b.drug_catalog_id::text, c.name_raw AS ten, b.noi_chua,
                   b.batch_code AS so_lo, b.expiry_date AS han_dung, b.unit AS don_vi,
                   b.quantity_on_hand - coalesce(so.tu_dau, 0) AS ton_dau,
                   b.quantity_on_hand - coalesce(so.tu_cuoi, 0) AS ton_cuoi,
                   coalesce(so.nhap, 0) AS so_nhap, coalesce(so.xuat, 0) AS so_xuat,
                   coalesce(so.chuyen, 0) AS so_chuyen
              FROM public.drug_batch b
              JOIN public.drug_catalog c
                ON c.id = b.drug_catalog_id AND c.clinic_id = b.clinic_id
              LEFT JOIN so ON so.drug_batch_id = b.id
             WHERE b.clinic_id = $1::uuid AND b.location_id = $5::uuid
               /* Xem khoảng ngày cũ: lô nhập SAU khoảng thì lúc ấy chưa có, không vẽ
                  dòng 0. Sổ ghi lùi ngày vẫn giữ nhờ hai điều kiện sau. */
               AND (b.created_at < $3
                    OR b.quantity_on_hand <> coalesce(so.tu_cuoi, 0)
                    OR coalesce(so.tu_dau, 0) <> coalesce(so.tu_cuoi, 0))
            """,
            identity.clinic_id,
            dau_ngay_vn(a),
            dau_ngay_vn(b + timedelta(days=1)),
            list(LOAI_VAT_LY),
            identity.location_id,
        )
    return {
        "tu": a.isoformat(),
        "den": b.isoformat(),
        "bang": [_bang_ra(ma, dong) for ma, dong in ba_bang(rows).items()],
    }


def _bang_ra(ma: str, dong: list[dict[str, Any]]) -> dict[str, Any]:
    """Một bảng gửi màn: cột đã sắp sẵn — "Khác" chen trước "Cuối" chỉ khi bảng có
    dòng khác 0, để màn chỉ vẽ."""
    co_khac = any(d["khac"] != 0 for d in dong)
    cot = [{"ma": k, "nhan": n, "goi_y": None} for k, n in COT_BANG[ma]]
    if co_khac:
        cot.insert(-1, {"ma": "khac", "nhan": "Khác", "goi_y": GOI_Y_KHAC})
    return {
        "ma": ma,
        "ten": TEN_BANG[ma],
        "cot": cot,
        "co_khac": co_khac,
        "dong": dong,
    }
