"""Báo cáo cuối ngày về HÀNG HOÁ (khuôn KiotViet), tách Thuốc / Dịch vụ.

Tách khỏi ``bao_cao_cuoi_ngay_service`` (tệp quá trần) ở tài chính chặng 4: cột
"Doanh thu thuần" của từng mặt hàng nay đọc SỔ DOANH THU (dịch vụ: lúc làm xong;
thuốc / vật tư: lúc thu — kế hoạch T1, M3) theo giờ sự việc trong khoảng, cùng một
luật với số "Doanh thu thuần" tổng (Tuyền chốt 22/12: tổng các dòng = số tổng).
Cột bán / trả (số lượng, doanh thu, giá trị trả) vẫn theo dòng phiếu thu và khoản
hoàn như trước.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any

import asyncpg

from clinicai.services.tai_chinh.doc.tien_bao_cao import TEN_LOAI


def so_tien(v: Any) -> int:
    """Tiền đọc từ DB → int; rác → 0 (không làm sập báo cáo)."""
    if v is None:
        return 0
    if isinstance(v, (int, Decimal, float)):
        return int(v)
    try:
        return int(Decimal(str(v)))
    except Exception:  # noqa: BLE001 — số rác từ DB không làm sập báo cáo
        return 0


def _so_luong(v: Any) -> float:
    try:
        return float(Decimal(str(v))) if v is not None else 0.0
    except Exception:  # noqa: BLE001 — số rác từ DB không làm sập báo cáo
        return 0.0


#: Cột ``hh_*`` (khuôn KiotViet): thuốc theo thuốc KHO (mã hàng = mã KiotViet),
#: dịch vụ theo mã chỉ định nếu có. Thuốc bán theo đơn vị khác đơn vị gốc là một
#: dòng riêng: 1 hộp + 3 gói không cộng thành 4. Dòng đơn vị gốc giữ khoá = mã
#: thuốc, khối tồn kho gắn theo khoá đó. ``bl`` = dòng hoá đơn; ``_NGUON`` /
#: ``_ID`` = nguồn của dòng (dòng hoá đơn hoặc dòng sổ doanh thu).
_COT = """
       CASE WHEN _NGUON = 'prescription' THEN c.ma_hang
            WHEN _NGUON = 'service_order' THEN so.service_code
            ELSE kh.service_code END AS hh_ma,
       coalesce(c.name_raw, bl.name_snapshot, so.service_name, kh.name) AS hh_ten,
       CASE WHEN _khac_goc THEN bl.unit ELSE coalesce(c.don_vi_ban, bl.unit) END
           AS hh_don_vi,
       coalesce(bl.drug_catalog_id::text
                    || CASE WHEN _khac_goc THEN ':' || public.chuan_don_vi(bl.unit)
                            ELSE '' END,
                so.service_code, kh.service_code, bl.name_snapshot) AS hh_khoa
""".replace(
    "_khac_goc",
    "(public.chuan_don_vi(bl.unit) <> ''"
    " AND public.chuan_don_vi(c.don_vi_ban) <> ''"
    " AND public.chuan_don_vi(bl.unit) <> public.chuan_don_vi(c.don_vi_ban))",
)
_JOIN = """
  LEFT JOIN drug_catalog c ON c.id = bl.drug_catalog_id AND c.clinic_id = $1::uuid
  LEFT JOIN service_order so
    ON _NGUON = 'service_order' AND so.id::text = _ID AND so.clinic_id = $1::uuid
  -- Dòng khám: nguồn "exam-<lượt>-selected-<service_price.id>".
  LEFT JOIN service_price kh
    ON _NGUON = 'exam' AND kh.clinic_id = $1::uuid
   AND kh.id::text = substring(_ID from 'selected-(.*)$')
"""


def _theo(nguon: str, nguon_id: str, sql: str) -> str:
    return sql.replace("_NGUON", nguon).replace("_ID", nguon_id)


#: Cột + JOIN hàng hoá cho câu đọc DÒNG HOÁ ĐƠN ``bl`` (phiếu thu, khoản hoàn).
HANG_HOA_COT = _theo("bl.source_type", "bl.source_id", _COT)
HANG_HOA_JOIN = _theo("bl.source_type", "bl.source_id", _JOIN)

#: Doanh thu thuần theo mặt hàng từ SỔ DOANH THU trong ``[$2, $3)``; ``$4`` cơ
#: sở (rỗng = mọi cơ sở). Nguồn chưa có dòng hoá đơn (dịch vụ làm xong chưa thu)
#: vẫn có khoá: mã chỉ định / giá khám. Loại tiền = loại của dòng hoá đơn gần nhất,
#: chưa có thì theo nhóm (thuốc → quầy thuốc, còn lại → dịch vụ).
_DOANH_THU_SQL = (
    """
WITH dt AS (
    SELECT d.nguon_loai, d.nguon_id, d.nhom, sum(d.so_tien) AS thuan
      FROM public.so_doanh_thu d
     WHERE d.clinic_id = $1::uuid AND d.luc >= $2 AND d.luc < $3
       AND d.loai <> 'DAU_KY'
       AND ($4::uuid IS NULL
            OR public.co_so_cua_luot($1::uuid, d.visit_id) = $4::uuid)
     GROUP BY d.nguon_loai, d.nguon_id, d.nhom
    HAVING sum(d.so_tien) <> 0
)
SELECT dt.thuan,
       coalesce(bl.kind, CASE WHEN dt.nhom = 'THUOC' THEN 'thuoc'
                              ELSE 'dich_vu' END) AS kind,
"""
    + _theo("dt.nguon_loai", "dt.nguon_id", _COT)
    + """
  FROM dt
  LEFT JOIN LATERAL (
       SELECT x.* FROM public.payment_bill_line x
        WHERE x.clinic_id = $1::uuid AND x.billing_owner = 'CLINIC'
          AND x.source_type = dt.nguon_loai AND x.source_id = dt.nguon_id
        ORDER BY x.created_at DESC LIMIT 1) bl ON true
"""
    + _theo("dt.nguon_loai", "dt.nguon_id", _JOIN)
)


async def doanh_thu_hang_hoa(
    conn: asyncpg.Connection,
    clinic_id: str,
    *,
    tu_luc: datetime,
    den_luc: datetime,
    co_so: str | None,
) -> list[dict[str, Any]]:
    """Dòng (kind, hh_*, thuan) của sổ doanh thu trong ``[tu_luc, den_luc)``."""
    rows = await conn.fetch(_DOANH_THU_SQL, clinic_id, tu_luc, den_luc, co_so)
    return [dict(r) for r in rows]


def gom_hang_hoa(
    ban: Iterable[Mapping[str, Any]],
    tra: Iterable[Mapping[str, Any]],
    thuan: Iterable[Mapping[str, Any]] = (),
) -> dict[str, dict[str, Any]]:
    """``ban``: dòng hoá đơn của lần thu PAID trong khoảng. ``tra``: dòng hoàn
    ĐÃ XONG của khoản hoàn trong khoảng. ``thuan``: dòng sổ doanh thu trong khoảng
    (``doanh_thu_hang_hoa``). Một mặt hàng = một ``hh_khoa``; xếp doanh thu giảm
    dần như KiotViet. Thuần."""
    ra: dict[str, dict[str, dict[str, Any]]] = {k: {} for k in TEN_LOAI}

    def o(r: Mapping[str, Any]) -> dict[str, Any] | None:
        loai = r.get("kind")
        if loai not in ra:
            return None
        khoa = str(r.get("hh_khoa") or r.get("hh_ten") or "?")
        return ra[loai].setdefault(
            khoa,
            {"ma": r.get("hh_ma"), "ten": r.get("hh_ten") or "Không tên"}
            | {"khoa": khoa}
            | {"don_vi": r.get("hh_don_vi"), "sl_ban": 0.0, "doanh_thu": 0}
            | {"sl_tra": 0.0, "gia_tri_tra": 0, "doanh_thu_thuan": 0},
        )

    for r in ban:
        if (m := o(r)) is not None:
            m["sl_ban"] += _so_luong(r.get("so_luong"))
            m["doanh_thu"] += so_tien(r.get("thanh_tien"))
    for r in tra:
        if (m := o(r)) is not None:
            m["sl_tra"] += _so_luong(r.get("so_luong"))
            m["gia_tri_tra"] += so_tien(r.get("thanh_tien"))
    for r in thuan:
        if (m := o(r)) is not None:
            m["doanh_thu_thuan"] += so_tien(r.get("thuan"))
    kq: dict[str, dict[str, Any]] = {}
    for loai, mat_hang in ra.items():
        dong = sorted(mat_hang.values(), key=lambda m: (-m["doanh_thu"], m["ten"]))
        kq[loai] = {
            "tong": {
                "so_mat_hang": len(dong),
                "sl_ban": sum(m["sl_ban"] for m in dong),
                "doanh_thu": sum(m["doanh_thu"] for m in dong),
                "sl_tra": sum(m["sl_tra"] for m in dong),
                "gia_tri_tra": sum(m["gia_tri_tra"] for m in dong),
                "doanh_thu_thuan": sum(m["doanh_thu_thuan"] for m in dong),
            },
            "dong": dong,
        }
    return kq


__all__ = [
    "HANG_HOA_COT",
    "HANG_HOA_JOIN",
    "doanh_thu_hang_hoa",
    "gom_hang_hoa",
    "so_tien",
]
