"""Khung "Sổ tiền của khách" ở màn Nợ và ví khách: số hiện tại, phiếu theo lượt
(``so_khach_phieu.py``), lịch sử biến động.

Số hiện tại và lịch sử cùng đọc ``so_nghia_vu`` trong MỘT ảnh dữ liệu, nên dòng mới
nhất của lịch sử luôn bằng bốn số ở đầu khung. Số dư sau mỗi dòng là của CẢ KHÁCH
(cộng dồn chênh lệch mọi phần theo thứ tự ghi), không phải của riêng phần ấy.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import asyncpg

from clinicai.api.exceptions import NotFoundError, ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.core.tran import dem_va_bi_cat
from clinicai.events.catalogue import DANH_MUC
from clinicai.permissions.can import doi_quyen
from clinicai.services.lenh_kham_core import ma_uuid
from clinicai.services.tai_chinh.doc.nghia_vu import so_du
from clinicai.services.tai_chinh.doc.so_khach_phieu import phieu_theo_luot
from clinicai.services.tai_chinh.ghi.xu_ly_no import QUYEN_XU_LY

#: Trần: lượt (mỗi lượt tính lại hoá đơn) và dòng lịch sử. Chạm trần thì màn nói.
TRAN_LUOT = 30
TRAN_BIEN_DONG = 200

_KHONG_THAY = "Không tìm thấy khách này."

_KHACH_SQL = """
SELECT clinic_patient_id::text AS khach_id, full_name, patient_code, phone_primary
  FROM public.patient
 WHERE clinic_id = $1::uuid AND clinic_patient_id = $2::uuid
"""

#: Lượt đang còn số dư (nợ, ví, nhận trước, chờ hoàn) giữ lại trước, rồi tới lượt
#: mới nhất — nợ cũ không bao giờ bị trần cắt mất trước một lượt đã xong.
_LUOT_SQL = """
SELECT * FROM (
    SELECT v.visit_id::text AS visit_id, v.created_at,
           (coalesce(v.checked_in_at, v.created_at)
                AT TIME ZONE 'Asia/Ho_Chi_Minh')::date AS ngay
      FROM public.visit v
      LEFT JOIN LATERAL (
           SELECT s.so_du_khach_no + s.so_du_vi + s.so_du_nhan_truoc
                      + s.so_du_cho_hoan > 0 AS con
             FROM public.so_nghia_vu s
            WHERE s.clinic_id = v.clinic_id
              AND s.clinic_patient_id = v.clinic_patient_id
              AND s.phan = 'luot:' || v.visit_id::text
            ORDER BY s.seq DESC LIMIT 1) c ON true
     WHERE v.clinic_id = $1::uuid AND v.clinic_patient_id = $2::uuid
     ORDER BY coalesce(c.con, false) DESC, v.created_at DESC
     LIMIT $3) x
 ORDER BY x.created_at DESC
"""
_DEM_LUOT_SQL = """
SELECT count(*) FROM public.visit
 WHERE clinic_id = $1::uuid AND clinic_patient_id = $2::uuid
"""

#: Mã trong payload là chữ: chỉ ép kiểu khi đúng dạng uuid (CASE), rác thì NULL.
_UUID = (
    "CASE WHEN {x} ~* '^[0-9a-f]{{8}}(-[0-9a-f]{{4}}){{3}}-[0-9a-f]{{12}}$'"
    " THEN ({x})::uuid END"
)
_BIEN_DONG_SQL = f"""
WITH so AS (
    SELECT s.*,
           sum(s.chenh_vi) OVER w AS vi_sau,
           sum(s.chenh_nhan_truoc) OVER w AS nhan_truoc_sau,
           sum(s.chenh_cho_hoan) OVER w AS cho_hoan_sau,
           sum(s.chenh_khach_no) OVER w AS khach_no_sau
      FROM public.so_nghia_vu s
     WHERE s.clinic_id = $1::uuid AND s.clinic_patient_id = $2::uuid
    WINDOW w AS (ORDER BY s.seq)
), moi AS (SELECT * FROM so ORDER BY seq DESC LIMIT $3)
SELECT m.id::text AS id, m.luc, m.loai, m.phan, m.su_kien_ten,
       m.chenh_vi, m.chenh_nhan_truoc, m.chenh_cho_hoan, m.chenh_khach_no,
       m.vi_sau, m.nhan_truoc_sau, m.cho_hoan_sau, m.khach_no_sau,
       coalesce(pc.method = 'VI', false) AS tra_vi, v.visit_id::text AS visit_id,
       (coalesce(v.checked_in_at, v.created_at)
            AT TIME ZONE 'Asia/Ho_Chi_Minh')::date AS ngay,
       o.service_name AS dich_vu, st.full_name AS nguoi
  FROM moi m
  LEFT JOIN public.domain_event e
    ON e.clinic_id = m.clinic_id AND e.event_id = m.su_kien_id
  LEFT JOIN public.payment_cycle pc
    ON pc.clinic_id = m.clinic_id
   AND pc.payment_cycle_id = {_UUID.format(x="e.payload->>'payment_cycle_id'")}
  -- Dòng của phần ví / liệu trình không mang lượt: lấy lượt của sự kiện sinh ra nó.
  -- Phần ví thì CHỈ khi sự kiện đúng là lần trả bằng ví: sổ ghi trễ thì chênh lệch
  -- ví rơi vào sự kiện của lượt khác, nêu lượt ấy là kể sai.
  LEFT JOIN public.visit v
    ON v.clinic_id = m.clinic_id AND v.clinic_patient_id = m.clinic_patient_id
   AND v.visit_id = coalesce(m.visit_id,
           CASE WHEN m.phan <> 'vi' OR pc.method = 'VI'
                THEN {_UUID.format(x="e.payload->>'visit_id'")} END)
  LEFT JOIN public.service_order o
    ON o.clinic_id = m.clinic_id
   AND o.id = {_UUID.format(x="e.payload->>'service_order_id'")}
  LEFT JOIN public.staff st ON st.id = m.boi
 ORDER BY m.seq DESC
"""
_DEM_BIEN_DONG_SQL = """
SELECT count(*) FROM public.so_nghia_vu
 WHERE clinic_id = $1::uuid AND clinic_patient_id = $2::uuid
"""


def _noi(r: Mapping[str, Any]) -> str:
    if r["ngay"] is not None:
        return f"lượt khám ngày {r['ngay']:%d/%m/%Y}"
    return "liệu trình" if str(r["phan"]).startswith("lieu_trinh:") else "lượt khám"


def viec_gi(r: Mapping[str, Any]) -> str:
    """Việc gì làm số dư đổi, lời thường. Tên sự kiện lấy ở danh mục sự kiện (cùng
    chữ với dòng thời gian của khách). Thuần."""
    if r["loai"] == "DAU_KY":
        return "Số dư mang sang khi bắt đầu ghi sổ"
    if r["phan"] == "vi":
        return "Dùng tiền trong ví" if int(r["chenh_vi"]) < 0 else "Tiền về lại ví"
    if r["loai"] == "THU" and r["tra_vi"]:
        return "Trả bằng ví"
    sk = DANH_MUC.get(r["su_kien_ten"] or "")
    ten = sk.nhan if sk is not None else "Cập nhật số dư"
    return f"{ten}: {r['dich_vu']}" if r["dich_vu"] else ten


def vi_tu_dau(r: Mapping[str, Any]) -> str | None:
    """Tiền ví vào từ đâu / đi đâu; ``None`` = dòng không đụng ví. Thuần."""
    vi, noi = int(r["chenh_vi"]), _noi(r)
    if vi == 0 or r["loai"] == "DAU_KY":
        return None
    if r["phan"] == "vi":
        if r["ngay"] is None:
            return "Xem lần trả bằng Ví ở phiếu theo lượt khám"
        return (
            f"Lấy tiền ví trả cho {noi}"
            if vi < 0
            else f"Bỏ lần trả bằng ví của {noi}, tiền về lại ví"
        )
    if vi > 0:
        return f"Tiền dư của {noi} vào ví"
    if r["loai"] == "HOAN":
        return f"Lấy tiền dư của {noi} trong ví để hoàn cho khách"
    return f"Tiền rời ví, về lại {noi}"


def _bien_dong_ra(r: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": r["id"],
        "luc": r["luc"].isoformat(),
        "viec": viec_gi(r),
        "giai_thich": vi_tu_dau(r),
        "visit_id": r["visit_id"],
        "ngay_kham": r["ngay"].isoformat() if r["ngay"] else None,
        "nguoi": r["nguoi"],
        "chenh": {
            "vi": int(r["chenh_vi"]),
            "nhan_truoc": int(r["chenh_nhan_truoc"]),
            "cho_hoan": int(r["chenh_cho_hoan"]),
            "khach_no": int(r["chenh_khach_no"]),
        },
        "sau": {
            "vi": int(r["vi_sau"]),
            "nhan_truoc": int(r["nhan_truoc_sau"]),
            "cho_hoan": int(r["cho_hoan_sau"]),
            "khach_no": int(r["khach_no_sau"]),
        },
    }


async def _doc_khung_so_khach(
    conn: asyncpg.Connection, cid: str, kh: str
) -> dict[str, Any]:
    khach = await conn.fetchrow(_KHACH_SQL, cid, kh)
    if khach is None:
        raise NotFoundError(_KHONG_THAY)
    luc = await conn.fetchval("SELECT clock_timestamp()")
    sd = await so_du(conn, clinic_id=cid, clinic_patient_id=kh, luc=luc)
    luot = await conn.fetch(_LUOT_SQL, cid, kh, TRAN_LUOT)
    cat_luot = await dem_va_bi_cat(
        conn,
        cau_dem=_DEM_LUOT_SQL,
        tham_so=[cid, kh],
        so_dong=len(luot),
        tran=TRAN_LUOT,
        ten_bang="so_khach.luot",
    )
    bien_dong = await conn.fetch(_BIEN_DONG_SQL, cid, kh, TRAN_BIEN_DONG)
    cat_bd = await dem_va_bi_cat(
        conn,
        cau_dem=_DEM_BIEN_DONG_SQL,
        tham_so=[cid, kh],
        so_dong=len(bien_dong),
        tran=TRAN_BIEN_DONG,
        ten_bang="so_khach.bien_dong",
    )
    return {
        "khach_id": khach["khach_id"],
        "ten_khach": khach["full_name"],
        "ma_khach": khach["patient_code"],
        "so_dien_thoai": khach["phone_primary"],
        "so_du": {
            "vi": sd.vi,
            "nhan_truoc": sd.nhan_truoc,
            "cho_hoan": sd.cho_hoan,
            "khach_no": sd.khach_no,
        },
        "phieu": await phieu_theo_luot(conn, cid, luot),
        "luot": {"dang_xem": len(luot), **cat_luot},
        "bien_dong": [_bien_dong_ra(r) for r in bien_dong],
        "dong_so": {"dang_xem": len(bien_dong), **cat_bd},
    }


async def so_tien_cua_khach(
    pool: asyncpg.Pool, identity: StaffIdentity, *, khach: object
) -> dict[str, Any]:
    """Cả khung của một khách. Mã rác, khách phòng khám khác → 404."""
    cid = identity.clinic_id
    async with pool.acquire() as conn:
        # Ngoài giao dịch chỉ-đọc: kiểm quyền có ghi vết.
        await doi_quyen(conn, identity, QUYEN_XU_LY)
        try:
            kh = ma_uuid(khach, _KHONG_THAY)
        except ValidationError:
            raise NotFoundError(_KHONG_THAY) from None
        # Một ảnh dữ liệu cho mọi câu đọc: thu tiền chen giữa không làm lệch số.
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            return await _doc_khung_so_khach(conn, cid, kh)


__all__ = [
    "TRAN_BIEN_DONG",
    "TRAN_LUOT",
    "so_tien_cua_khach",
    "vi_tu_dau",
    "viec_gi",
]
