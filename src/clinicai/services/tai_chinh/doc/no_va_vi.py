"""Màn "Nợ và ví khách" của quản lý — đọc từ sổ nghĩa vụ (kế hoạch 4.6, M14).

Nợ cần nhắc TÍNH RA, không lưu cờ "quá hạn": mỗi phần đang có khách nợ, tuổi nợ =
số ngày (giờ Việt Nam) từ lần nợ bắt đầu (dòng đầu sau lần cuối nợ về 0) tới hôm
nay; cần nhắc khi tuổi ≥ số ngày quản lý đặt.
"""

from __future__ import annotations

from typing import Any

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.core.tran import canh_bao_neu_day
from clinicai.permissions.can import doi_quyen
from clinicai.services.cong_no_service import tien_vn
from clinicai.services.tai_chinh.doc.nghia_vu import sql_luot_da_ve
from clinicai.services.tai_chinh.ghi.xu_ly_no import QUYEN_XU_LY, so_ngay_nhac

NHOM_TUOI = ("0–7 ngày", "8–30 ngày", "31–60 ngày", "Trên 60 ngày")


def nhom_tuoi(ngay: int) -> str:
    """Nhóm tuổi nợ (kế hoạch 4.6). Thuần."""
    for tran, ten in zip((7, 30, 60), NHOM_TUOI, strict=False):
        if ngay <= tran:
            return ten
    return NHOM_TUOI[-1]


_NO_SQL = (
    """
WITH cuoi AS (
    SELECT DISTINCT ON (clinic_patient_id, phan)
           clinic_patient_id, phan, visit_id, so_du_khach_no
      FROM public.so_nghia_vu
     WHERE clinic_id = $1::uuid
     ORDER BY clinic_patient_id, phan, seq DESC
)
SELECT n.clinic_patient_id::text AS khach, n.phan, n.visit_id::text AS visit_id,
       n.so_du_khach_no AS so_tien, p.full_name, p.patient_code, p.phone_primary,
       (v.checked_in_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date AS ngay_kham,
       (now() AT TIME ZONE 'Asia/Ho_Chi_Minh')::date
         - (b.tu_luc AT TIME ZONE 'Asia/Ho_Chi_Minh')::date AS tuoi_ngay
  FROM cuoi n
  JOIN public.patient p ON p.clinic_patient_id = n.clinic_patient_id
  LEFT JOIN public.visit v ON v.clinic_id = $1::uuid AND v.visit_id = n.visit_id
  CROSS JOIN LATERAL (
       SELECT min(s.luc) AS tu_luc FROM public.so_nghia_vu s
        WHERE s.clinic_id = $1::uuid AND s.clinic_patient_id = n.clinic_patient_id
          AND s.phan = n.phan
          AND s.seq > coalesce((
              SELECT max(z.seq) FROM public.so_nghia_vu z
               WHERE z.clinic_id = $1::uuid
                 AND z.clinic_patient_id = n.clinic_patient_id
                 AND z.phan = n.phan AND z.so_du_khach_no = 0), 0)) b
 WHERE n.so_du_khach_no > 0
   -- Nợ theo lượt chỉ là NỢ khi lượt đã về (cùng luật "Khách còn nợ", 22/12).
   AND (n.phan NOT LIKE 'luot:%' OR (v.visit_id IS NOT NULL AND """
    + sql_luot_da_ve("v")
    + """))
 ORDER BY tuoi_ngay DESC, so_tien DESC
"""
)

_XOA_SQL = """
SELECT x.id::text AS id, x.visit_id::text AS visit_id, x.so_tien, x.ly_do, x.luc,
       x.khoi_phuc_luc, x.ly_do_khoi_phuc, p.full_name, p.patient_code,
       sb.full_name AS boi_ten, sk.full_name AS khoi_phuc_boi_ten
  FROM public.xoa_no x
  JOIN public.patient p ON p.clinic_patient_id = x.clinic_patient_id
  LEFT JOIN public.staff sb ON sb.id = x.boi
  LEFT JOIN public.staff sk ON sk.id = x.khoi_phuc_boi
 WHERE x.clinic_id = $1::uuid
 ORDER BY x.luc DESC
 LIMIT 200
"""
_TRAN_XOA = 200  # chỉ hiện 200 lần xoá gần nhất; chạm trần thì log kêu


#: Ví theo PHẦN (lượt / liệu trình) còn > 0, kèm ví cả khách — gồm phần ``vi`` (âm
#: bằng số đã trả bằng ví). Tiền thừa nằm ở phần sinh ra nó (3c).
_VI_SQL = """
WITH cuoi AS (
    SELECT DISTINCT ON (clinic_patient_id, phan)
           clinic_patient_id, phan, visit_id, so_du_vi
      FROM public.so_nghia_vu
     WHERE clinic_id = $1::uuid
     ORDER BY clinic_patient_id, phan, seq DESC
), tong AS (
    SELECT clinic_patient_id, sum(so_du_vi) AS vi_khach FROM cuoi GROUP BY 1
)
SELECT c.clinic_patient_id::text AS khach, c.phan, c.visit_id::text AS visit_id,
       c.so_du_vi AS so_tien, t.vi_khach, p.full_name, p.patient_code,
       p.phone_primary,
       (v.checked_in_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date AS ngay_kham
  FROM cuoi c
  JOIN tong t ON t.clinic_patient_id = c.clinic_patient_id
  JOIN public.patient p ON p.clinic_patient_id = c.clinic_patient_id
  LEFT JOIN public.visit v ON v.clinic_id = $1::uuid AND v.visit_id = c.visit_id
   -- Khách đã tiêu hết ví: phần gốc vẫn dương (đối trừ nằm ở phần 'vi') mà không
   -- còn đồng nào — không phải việc của ai.
 WHERE c.so_du_vi > 0 AND c.phan <> 'vi' AND t.vi_khach > 0
 ORDER BY p.full_name, c.phan
"""


def dong_vi(r: Any, co_the_xu_ly: bool) -> dict[str, Any]:
    """Một khoản ví + hoàn được tối đa bao nhiêu. Hoàn theo LƯỢT (phiếu hoàn tiền
    thừa); ví cả khách nhỏ hơn khoản này = một phần đã trả lượt khác, chỉ hoàn được
    phần còn lại."""
    la_luot = str(r["phan"]).startswith("luot:")
    so_tien, vi_khach = int(r["so_tien"]), int(r["vi_khach"])
    con_lai = max(0, min(so_tien, vi_khach))
    toi_da = con_lai if la_luot else 0
    ly_do_khong = (
        "Tiền trả trước liệu trình — hoàn ở màn liệu trình."
        if not la_luot
        else f"Khách đã dùng một phần trả lượt khác — ví còn {tien_vn(vi_khach)}đ."
        if vi_khach < so_tien
        else None
    )
    return {
        "khach_id": r["khach"],
        "ten_khach": r["full_name"],
        "ma_khach": r["patient_code"],
        "so_dien_thoai": r["phone_primary"],
        "visit_id": r["visit_id"],
        "ngay_kham": r["ngay_kham"].isoformat() if r["ngay_kham"] else None,
        "nguon": "Lượt khám" if la_luot else "Liệu trình",
        "so_tien": so_tien,
        "vi_khach": vi_khach,
        "con_lai": con_lai,  # số còn dùng được của khoản này — màn hiện số này
        "co_the_hoan": co_the_xu_ly and toi_da > 0,
        "hoan_toi_da": toi_da,
        # Vì sao không hoàn được cả khoản (màn hiện dưới tên khách).
        "ly_do_khong": ly_do_khong,
    }


def dong_no(r: Any, so_ngay: int, co_the_xu_ly: bool) -> dict[str, Any]:
    tuoi = int(r["tuoi_ngay"] or 0)
    la_luot = str(r["phan"]).startswith("luot:")
    return {
        "khach_id": r["khach"],
        "ten_khach": r["full_name"],
        "ma_khach": r["patient_code"],
        "so_dien_thoai": r["phone_primary"],
        "visit_id": r["visit_id"],
        "ngay_kham": r["ngay_kham"].isoformat() if r["ngay_kham"] else None,
        "nguon": "Lượt khám" if la_luot else "Liệu trình",
        "so_tien": int(r["so_tien"]),
        "tuoi_ngay": tuoi,
        "nhom_tuoi": nhom_tuoi(tuoi),
        "can_nhac": tuoi >= so_ngay,
        # Xoá theo lượt; nợ của liệu trình (làm vượt trả trước) sửa ở liệu trình.
        "co_the_xoa": co_the_xu_ly and la_luot,
    }


def dong_xoa(r: Any, co_the_xu_ly: bool) -> dict[str, Any]:
    con = r["khoi_phuc_luc"] is None
    return {
        "id": r["id"],
        "visit_id": r["visit_id"],
        "ten_khach": r["full_name"],
        "ma_khach": r["patient_code"],
        "so_tien": int(r["so_tien"]),
        "ly_do": r["ly_do"],
        "luc": r["luc"].isoformat(),
        "boi": r["boi_ten"],
        "con_hieu_luc": con,
        "khoi_phuc_luc": None if con else r["khoi_phuc_luc"].isoformat(),
        "khoi_phuc_boi": r["khoi_phuc_boi_ten"],
        "ly_do_khoi_phuc": r["ly_do_khoi_phuc"],
        "co_the_khoi_phuc": co_the_xu_ly and con,
    }


async def no_va_vi(pool: asyncpg.Pool, identity: StaffIdentity) -> dict[str, Any]:
    """Nợ của khách theo tuổi + các lần xoá nợ gần nhất + cờ cho màn. Chỉ người
    có quyền xử lý nợ (mặc định Quản lý, M14) mở được."""
    cid = identity.clinic_id
    async with pool.acquire() as conn:
        await doi_quyen(conn, identity, QUYEN_XU_LY)
        co_the_xu_ly = True
        so_ngay = await so_ngay_nhac(conn, cid)
        no = [dong_no(r, so_ngay, co_the_xu_ly) for r in await conn.fetch(_NO_SQL, cid)]
        xoa = [dong_xoa(r, co_the_xu_ly) for r in await conn.fetch(_XOA_SQL, cid)]
        canh_bao_neu_day("xoa_no.da_xoa", len(xoa), _TRAN_XOA)
        vi = [dong_vi(r, co_the_xu_ly) for r in await conn.fetch(_VI_SQL, cid)]
    return {
        "so_ngay_nhac": so_ngay,
        "co_the_xu_ly": co_the_xu_ly,
        "nhom_tuoi": list(NHOM_TUOI),
        "no": no,
        "da_xoa": xoa,
        "vi": vi,
    }


__all__ = [
    "NHOM_TUOI",
    "dong_no",
    "dong_vi",
    "dong_xoa",
    "nhom_tuoi",
    "no_va_vi",
]
