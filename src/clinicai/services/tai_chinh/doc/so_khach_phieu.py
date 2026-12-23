"""Phiếu thanh toán theo từng lượt của MỘT khách — phần B của khung "Sổ tiền của khách".

Không có phép tính tiền riêng ở đây, chỉ ghép ba câu trả lời đã có:

- còn phải trả gì: ``bill_service.hoa_don_con_no_lo`` (quầy đọc cùng hàm);
- đang giữ bao nhiêu, việc xong chưa: ``gia_tri.gia_tri_cac_luot`` (sổ nghĩa vụ đọc);
- phần dư đi đâu: ``nghia_vu.so_du_nguon``.

Dòng gom theo (source_type, source_id): dịch vụ trả hai lần vẫn là một dòng. Trên
mỗi dòng và cả phiếu: phải trả = đã trả − dư + còn thiếu + nợ đã xoá.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from typing import Any

import asyncpg

from clinicai.services.bill_service import DongHoaDon, HoaDon, hoa_don_con_no_lo
from clinicai.services.cong_no_service import tien_vn
from clinicai.services.phan_thu import TEN_HINH_THUC, TRA_VI, doc_phan_db, nhan_phan
from clinicai.services.tai_chinh.gia_tri import DongNguon, Nguon, gia_tri_cac_luot
from clinicai.services.tai_chinh.nghia_vu import KHONG, so_du_nguon
from clinicai.services.tai_chinh.thu_mot_phan import NAP_VI

#: Thứ tự dòng trên phiếu.
_THU_TU = (
    "exam",
    "service_order",
    "phu_thu",
    "vat_tu",
    "lieu_trinh",
    "prescription",
    NAP_VI,
)
#: Dòng không có bước "làm xong": hàng mua, tiền trả trước, tiền gửi ví.
_NHAN_KHONG_LAM = {
    "vat_tu": "Mua",
    "prescription": "Mua",
    "lieu_trinh": "Trả trước",
    NAP_VI: "Gửi ví",
}
_THEO_CHI_DINH = ("service_order", "phu_thu")

#: Tiền trên phiếu theo nguồn. Chỉ định / phụ thu mang sang lượt khác thì phiếu thu
#: ở lượt cũ — tìm theo mã nguồn ($3) nữa.
_TIEN_PHIEU_SQL = """
WITH dong AS (
    SELECT bl.source_type, bl.source_id, bl.visit_id, bl.name_snapshot,
           bl.line_total, bl.tra_cho, bl.created_at,
           c.status IN ('PAID', 'PENDING_VERIFICATION') AS song,
           coalesce(h.hoan, 0) AS hoan
      FROM public.payment_bill_line bl
      JOIN public.payment_cycle c
        ON c.clinic_id = bl.clinic_id AND c.payment_cycle_id = bl.payment_cycle_id
      LEFT JOIN LATERAL (
           SELECT sum(rl.amount) AS hoan
             FROM public.payment_refund_line rl
             JOIN public.payment_refund r
               ON r.clinic_id = rl.clinic_id AND r.refund_id = rl.refund_id
            WHERE rl.clinic_id = bl.clinic_id AND rl.payment_bill_line_id = bl.id
              AND r.status IN ('PENDING', 'COMPLETED')) h ON true
     WHERE bl.clinic_id = $1::uuid AND bl.billing_owner = 'CLINIC'
       AND (bl.visit_id = ANY($2::uuid[])
         OR (bl.source_type IN ('service_order', 'phu_thu')
             AND bl.source_id = ANY($3::text[])))
)
SELECT source_type, source_id, min(visit_id::text) AS visit_id,
       -- Dòng gốc trước, dòng trả nốt sau: lấy tên không có đuôi "(trả nốt)".
       (array_agg(name_snapshot ORDER BY tra_cho IS NOT NULL, created_at DESC))[1]
           AS ten,
       bool_or(song) AS co_song,
       coalesce(sum(line_total) FILTER (WHERE song AND hoan < line_total), 0) AS gia,
       coalesce((array_agg(line_total ORDER BY created_at DESC)
                 FILTER (WHERE song))[1], 0) AS gia_da_hoan_het,
       coalesce(sum(line_total - hoan) FILTER (WHERE song), 0) AS giu,
       coalesce(sum(hoan) FILTER (WHERE song), 0) AS hoan
  FROM dong
 GROUP BY source_type, source_id
"""

_TEN_VIEC_SQL = """
SELECT 'service_order' AS loai, id::text AS id, service_name AS ten
  FROM public.service_order WHERE clinic_id = $1::uuid AND id::text = ANY($2::text[])
UNION ALL
SELECT 'phu_thu', id::text, ten
  FROM public.luot_phu_thu WHERE clinic_id = $1::uuid AND id::text = ANY($2::text[])
"""

_LAN_THU_SQL = """
SELECT pc.payment_cycle_id::text AS id, pc.visit_id::text AS visit_id, pc.kind,
       pc.amount, pc.status, pc.method, coalesce(pc.paid_at, pc.created_at) AS luc,
       pc.closed_at, pc.close_reason, s.full_name AS nguoi,
       public.phan_thu_hieu_luc(pc.clinic_id, pc.payment_cycle_id, pc.method,
                                pc.amount) AS phan
  FROM public.payment_cycle pc
  LEFT JOIN public.staff s ON s.id = coalesce(pc.confirmed_by, pc.created_by)
 WHERE pc.clinic_id = $1::uuid AND pc.visit_id = ANY($2::uuid[])
"""

_LAN_HOAN_SQL = """
SELECT r.refund_id::text AS id, r.visit_id::text AS visit_id, r.amount, r.status,
       r.method, coalesce(r.completed_at, r.created_at) AS luc, r.reason,
       s.full_name AS nguoi
  FROM public.payment_refund r
  LEFT JOIN public.staff s ON s.id = coalesce(r.completed_by, r.created_by)
 WHERE r.clinic_id = $1::uuid AND r.visit_id = ANY($2::uuid[])
   AND r.status IN ('PENDING', 'COMPLETED')
"""

_NHAN_THU = {"thuoc": "Thu tiền thuốc", "dich_vu": "Thu tiền dịch vụ"}
_TRANG_THAI_THU = {
    "PAID": "Đã nhận",
    "PENDING_VERIFICATION": "Chờ xác minh",
    "VOIDED": "Đã huỷ",
    "CANCELLED": "Đã huỷ",
}


@dataclasses.dataclass(frozen=True)
class ConLai:
    """Phần hoá đơn còn phải thu của một nguồn (đã trừ nợ quản lý xoá)."""

    ten: str | None = None
    con_thieu: int = 0
    da_xoa: int = 0
    van_de: tuple[str, ...] = ()


def con_lai_theo_nguon(hd: HoaDon) -> dict[Nguon, ConLai]:
    """Gom hoá đơn còn phải thu theo nguồn. Thuần."""
    theo: dict[Nguon, list[DongHoaDon]] = {}
    for d in hd.dong:
        theo.setdefault((d.source_type, d.source_id), []).append(d)
    ra: dict[Nguon, ConLai] = {}
    for k in {**theo, **hd.truoc_xoa}:
        ds = theo.get(k, [])
        con = sum(int(d.thanh_tien or 0) for d in ds)
        ra[k] = ConLai(
            ten=ds[0].ten if ds else None,
            con_thieu=con,
            da_xoa=max(hd.truoc_xoa.get(k, con) - con, 0),
            van_de=tuple(d.van_de for d in ds if d.van_de),
        )
    return ra


def _trang_thai(k: Nguon, d: DongNguon | None) -> tuple[str, bool | None]:
    """(chữ, đã làm xong chưa — ``None`` = không có bước làm)."""
    if k[0] in _NHAN_KHONG_LAM:
        return _NHAN_KHONG_LAM[k[0]], None
    if d is not None and d.bo:
        return "Không làm", False
    xong = d is not None and d.ghi_nhan
    return ("Đã làm" if xong else "Chưa làm"), xong


def _ghi_chu(
    d: DongNguon | None, con: ConLai, *, hoan: int, vao_vi: int, cho_vi: int
) -> list[str]:
    cau = [*con.van_de]
    if d is not None and d.goi_tra_truoc is not None and not d.da_thu:
        cau.append("Đã trả trước ở liệu trình")
    if d is not None and d.giu_trong_goi:
        cau.append("Tiền giữ lại trong liệu trình")
    if hoan:
        cau.append(f"Hoàn cho khách {tien_vn(hoan)}đ")
    if vao_vi:
        cau.append(f"Dư {tien_vn(vao_vi)}đ, đã vào ví của khách")
    if cho_vi:
        cau.append(f"Dư {tien_vn(cho_vi)}đ, vào ví khi tiền chuyển khoản về")
    if con.da_xoa:
        cau.append(f"Quản lý đã xoá nợ {tien_vn(con.da_xoa)}đ")
    return cau


def mot_dong_phieu(
    k: Nguon,
    nguon: tuple[DongNguon, int] | None,
    phieu: Mapping[str, Any] | None,
    con: ConLai,
    ten: str,
) -> dict[str, Any] | None:
    """Một dòng của phiếu; ``None`` = nguồn này không có gì để kể (chưa chọn, bỏ
    trước khi trả, phiếu đã huỷ hết). Thuần."""
    d, gia_ghi = nguon or (None, 0)
    p = phieu or {}
    giu = d.giu if d is not None else int(p.get("giu") or 0)
    sd = so_du_nguon(d, gia_ghi) if d is not None and (d.ghi_nhan or d.bo) else KHONG
    vao_vi, cho_vi = sd.vi, sd.nhan_truoc
    if d is None and k[0] == NAP_VI:
        vao_vi = giu
    buoi_goi = d is not None and d.goi_tra_truoc is not None and d.ghi_nhan
    if not (giu or con.con_thieu or con.da_xoa or p.get("co_song") or buoi_goi):
        return None
    them = con.con_thieu + con.da_xoa
    gia = int(p.get("gia") or 0) + them or int(p.get("gia_da_hoan_het") or 0)
    trang_thai, xong = _trang_thai(k, d)
    return {
        "khoa": f"{k[0]}:{k[1]}",
        "ten": ten,
        "gia": gia,
        "phai_tra": giu - vao_vi - cho_vi + them,
        "da_tra": giu,
        "con_thieu": con.con_thieu,
        "da_xoa_no": con.da_xoa,
        "vao_vi": vao_vi,
        "trang_thai": trang_thai,
        "da_xong": xong,
        "ghi_chu": _ghi_chu(
            d, con, hoan=int(p.get("hoan") or 0), vao_vi=vao_vi, cho_vi=cho_vi
        ),
    }


def _lan_thu_ra(r: Mapping[str, Any]) -> dict[str, Any]:
    huy = r["status"] in ("VOIDED", "CANCELLED")
    hinh_thuc = (
        TEN_HINH_THUC[TRA_VI]
        if r["method"] == TRA_VI
        else nhan_phan(doc_phan_db(r["phan"]))
    )
    return {
        "id": r["id"],
        "luc": r["luc"].isoformat(),
        "nhan": _NHAN_THU.get(r["kind"], "Thu tiền"),
        "so_tien": int(r["amount"]),
        "hinh_thuc": hinh_thuc or "Không rõ hình thức",
        "trang_thai": _TRANG_THAI_THU.get(r["status"], r["status"]),
        "da_huy": huy,
        "cho_xac_minh": r["status"] == "PENDING_VERIFICATION",
        "huy_luc": r["closed_at"].isoformat() if huy and r["closed_at"] else None,
        "ly_do": r["close_reason"] if huy else None,
        "nguoi": r["nguoi"],
    }


def _lan_hoan_ra(r: Mapping[str, Any]) -> dict[str, Any]:
    cho = r["status"] == "PENDING"
    return {
        "id": r["id"],
        "luc": r["luc"].isoformat(),
        "nhan": "Hoàn tiền cho khách",
        "so_tien": -int(r["amount"]),
        "hinh_thuc": TEN_HINH_THUC.get(r["method"], r["method"]),
        "trang_thai": "Chờ chi" if cho else "Đã hoàn",
        "da_huy": False,
        "cho_xac_minh": cho,
        "huy_luc": None,
        "ly_do": r["reason"],
        "nguoi": r["nguoi"],
    }


async def _lan_tra(
    conn: asyncpg.Connection, clinic_id: str, luot: Sequence[str]
) -> dict[str, list[dict[str, Any]]]:
    """Các lần thu (cả chờ, cả đã huỷ) và lần hoàn của từng lượt, theo giờ."""
    ra: dict[str, list[dict[str, Any]]] = {v: [] for v in luot}
    for r in await conn.fetch(_LAN_THU_SQL, clinic_id, list(luot)):
        ra[r["visit_id"]].append(_lan_thu_ra(r))
    for r in await conn.fetch(_LAN_HOAN_SQL, clinic_id, list(luot)):
        ra[r["visit_id"]].append(_lan_hoan_ra(r))
    for ds in ra.values():
        ds.sort(key=lambda x: str(x["luc"]))
    return ra


def _gop_phieu_luot(
    luot: Mapping[str, Any],
    dong: list[dict[str, Any]],
    lan_tra: list[dict[str, Any]],
    canh_bao: list[str],
) -> dict[str, Any]:
    def tong(cot: str) -> int:
        return sum(int(d[cot]) for d in dong)

    return {
        "visit_id": luot["visit_id"],
        "ngay": luot["ngay"].isoformat(),
        "dong": dong,
        "lan_tra": lan_tra,
        "phai_tra": tong("phai_tra"),
        "da_tra": tong("da_tra"),
        "con_thieu": tong("con_thieu"),
        "da_xoa_no": tong("da_xoa_no"),
        "vao_vi": tong("vao_vi"),
        "canh_bao": canh_bao,
    }


async def phieu_theo_luot(
    conn: asyncpg.Connection, clinic_id: str, luot: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """Phiếu của từng lượt trong ``luot`` (``visit_id``, ``ngay``), giữ thứ tự; lượt
    không có khoản tiền nào thì bỏ."""
    ids = [str(v["visit_id"]) for v in luot]
    if not ids:
        return []
    nguon = await gia_tri_cac_luot(conn, clinic_id, ids)
    hoa_don = await hoa_don_con_no_lo(conn, clinic_id=clinic_id, visit_ids=ids)
    viec = [k[1] for k in nguon if k[0] in _THEO_CHI_DINH]
    phieu: dict[Nguon, Any] = {
        (r["source_type"], r["source_id"]): r
        for r in await conn.fetch(_TIEN_PHIEU_SQL, clinic_id, ids, viec)
    }
    ten_viec: dict[Nguon, str] = {
        (r["loai"], r["id"]): str(r["ten"])
        for r in await conn.fetch(_TEN_VIEC_SQL, clinic_id, viec)
    }
    con = {v: con_lai_theo_nguon(hd) for v, hd in hoa_don.items()}
    # Nguồn nào thuộc lượt nào: chỉ định / phụ thu theo lượt ĐANG giữ nó (đã sang
    # lượt khác ngoài danh sách thì lượt ấy kể), còn lại theo phiếu / hoá đơn.
    cua_luot: dict[str, dict[Nguon, None]] = {v: {} for v in ids}
    for k, (d, _) in nguon.items():
        cua_luot[d.visit_id][k] = None
    for k, r in phieu.items():
        if k not in nguon and k[0] not in _THEO_CHI_DINH:
            cua_luot[r["visit_id"]][k] = None
    for v, theo in con.items():
        cua_luot[v].update(dict.fromkeys(theo))
    lan_tra = await _lan_tra(conn, clinic_id, ids)
    ra = []
    for luot_nay, v in zip(luot, ids, strict=True):
        dong = []
        for k in sorted(cua_luot[v], key=lambda k: (_THU_TU.index(k[0]), k[1])):
            cl, p = con[v].get(k, ConLai()), phieu.get(k)
            ten = (p["ten"] if p else None) or cl.ten or ten_viec.get(k) or "Phí khám"
            if (dg := mot_dong_phieu(k, nguon.get(k), p, cl, ten)) is not None:
                dong.append(dg)
        if dong or lan_tra[v]:
            canh_bao = hoa_don[v].van_de_luot
            ra.append(_gop_phieu_luot(luot_nay, dong, lan_tra[v], canh_bao))
    return ra


__all__ = ["ConLai", "con_lai_theo_nguon", "mot_dong_phieu", "phieu_theo_luot"]
