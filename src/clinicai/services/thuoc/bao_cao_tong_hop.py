"""Báo cáo tổng hợp kho thuốc — ba bảng theo LÔ trong một khoảng ngày (08/12/2026).

* **Kho**  : Đầu · Nhập · Xuất quầy · Cuối  — các hàng lô ở KHO.
* **Quầy** : Đầu · Kho→Quầy · Xuất bán · Cuối — các hàng lô ở QUẦY.
* **Tổng** : Đầu · Nhập · Xuất (bán) · Cuối — cộng KHO + QUẦY của cùng một lô; chuyển
  nội bộ triệt tiêu nên không hiện.

Cùng nguồn với "Báo cáo kho" (XNT): sổ `inventory_txn` loại VẬT LÝ, tồn đầu / cuối tính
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

_SO = ("dau", "nhap", "xuat", "khac", "cuoi")


def _so_le(x: Any) -> Decimal:
    return Decimal(0) if x is None else Decimal(x)


def _dong_theo_noi(r: Mapping[str, Any], bang: str) -> dict[str, Decimal]:
    """Một hàng lô (sổ đã cộng theo loại) → năm con số của bảng `bang`.

    `khac` tính bằng phần còn lại để dòng luôn khớp; phần ấy đúng bằng điều chỉnh +
    huỷ + khách trả (+ nhập thẳng quầy) vì mọi loại sổ vật lý đã nằm trong năm nhóm.
    """
    dau, cuoi = _so_le(r["ton_dau"]), _so_le(r["ton_cuoi"])
    chuyen = _so_le(r["chuyen"])
    if bang == "kho":
        nhap, xuat = _so_le(r["nhan"]), -chuyen
    elif bang == "quay":
        nhap, xuat = chuyen, _so_le(r["ban"])
    else:  # tong — chuyển nội bộ không phải nhập / xuất
        nhap, xuat = _so_le(r["nhan"]), _so_le(r["ban"])
    return {
        "dau": dau,
        "nhap": nhap,
        "xuat": xuat,
        "khac": cuoi - dau - nhap + xuat,
        "cuoi": cuoi,
    }


def ba_bang(hang_lo: Iterable[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Hàng lô (mỗi `drug_batch` một hàng, có `noi_chua`) → ba bảng. Thuần.

    Bảng Tổng gộp hai hàng KHO / QUẦY cùng thuốc + số lô + đơn vị. Dòng mà cả năm
    con số đều 0 thì bỏ (lô không tồn, không phát sinh trong khoảng xem).
    """
    ra: dict[str, dict[tuple[str, str, str], dict[str, Any]]] = {
        "kho": {},
        "quay": {},
        "tong": {},
    }
    for r in hang_lo:
        noi = "kho" if r["noi_chua"] == "KHO" else "quay"
        don_vi = (r["don_vi"] or "").strip().lower()
        khoa = (str(r["drug_catalog_id"]), r["so_lo"] or "", don_vi)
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
    return {
        bang: sorted(
            (d for d in dong.values() if any(d[k] != 0 for k in _SO)), key=_thu_tu
        )
        for bang, dong in ra.items()
    }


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
            """
            WITH so AS (
                SELECT t.drug_batch_id,
                       sum(t.quantity) AS tu_dau,
                       sum(t.quantity) FILTER (WHERE t.performed_at >= $3) AS tu_cuoi,
                       sum(t.quantity) FILTER (WHERE t.performed_at < $3
                           AND t.txn_type = 'RECEIVE') AS nhan,
                       sum(t.quantity) FILTER (WHERE t.performed_at < $3
                           AND t.txn_type IN ('CHUYEN_RA', 'CHUYEN_VAO')) AS chuyen,
                       sum(-t.quantity) FILTER (WHERE t.performed_at < $3
                           AND t.txn_type IN ('DISPENSE', 'DISPENSE_REVERSAL')) AS ban
                  FROM public.inventory_txn t
                 WHERE t.clinic_id = $1::uuid
                   AND t.performed_at >= $2
                   AND t.txn_type = ANY($4::text[])
                 GROUP BY t.drug_batch_id
            )
            SELECT b.drug_catalog_id::text, c.name_raw AS ten, b.noi_chua,
                   b.batch_code AS so_lo, b.expiry_date AS han_dung, b.unit AS don_vi,
                   b.quantity_on_hand - coalesce(so.tu_dau, 0) AS ton_dau,
                   b.quantity_on_hand - coalesce(so.tu_cuoi, 0) AS ton_cuoi,
                   coalesce(so.nhan, 0) AS nhan, coalesce(so.chuyen, 0) AS chuyen,
                   coalesce(so.ban, 0) AS ban
              FROM public.drug_batch b
              JOIN public.drug_catalog c
                ON c.id = b.drug_catalog_id AND c.clinic_id = b.clinic_id
              LEFT JOIN so ON so.drug_batch_id = b.id
             WHERE b.clinic_id = $1::uuid AND b.location_id = $5::uuid
            """,
            identity.clinic_id,
            dau_ngay_vn(a),
            dau_ngay_vn(b + timedelta(days=1)),
            list(LOAI_VAT_LY),
            identity.location_id,
        )
    bang = ba_bang(rows)
    return {
        "tu": a.isoformat(),
        "den": b.isoformat(),
        "bang": [
            {
                "ma": ma,
                "ten": TEN_BANG[ma],
                "cot": [{"ma": k, "nhan": n} for k, n in COT_BANG[ma]],
                "co_khac": any(d["khac"] != 0 for d in dong),
                "dong": dong,
            }
            for ma, dong in bang.items()
        ],
    }
