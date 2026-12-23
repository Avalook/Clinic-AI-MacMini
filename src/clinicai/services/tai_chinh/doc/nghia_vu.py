"""Số dư nghĩa vụ của một khách tại một thời điểm — đọc từ sổ nghĩa vụ.

Chặng 3 (kế hoạch mục 4.5, 4.6). Ví, nhận trước, chờ hoàn là phòng khám nợ khách;
khách nợ là khách nợ phòng khám; nợ đã xoá là phần nợ quản lý đã xoá (còn hiệu
lực). Số dư tại ``luc`` = dòng cuối trước ``luc`` của từng phần, cộng lại — đọc lại
hôm nào cũng ra cùng số.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime
from typing import Any

import asyncpg

from clinicai.services.co_so_bao_cao import sql_cua_co_so_ngung


@dataclasses.dataclass(frozen=True)
class SoDu:
    """VND. ``vi``: tiền khách để lại, dùng được lần sau. ``nhan_truoc``: đã trả
    cho việc chưa làm. ``cho_hoan``: đã hứa trả, chưa chi. ``khach_no``: đã làm
    (đã ghi doanh thu) mà chưa trả. ``no_da_xoa``: nợ quản lý đã xoá, tính tới nay
    — phương trình cân trừ phần tăng của nó (kế hoạch 4.6)."""

    vi: int
    nhan_truoc: int
    cho_hoan: int
    khach_no: int
    no_da_xoa: int = 0


_SO_DU_SQL = """
SELECT coalesce(sum(so_du_vi), 0) AS vi,
       coalesce(sum(so_du_nhan_truoc), 0) AS nhan_truoc,
       coalesce(sum(so_du_cho_hoan), 0) AS cho_hoan,
       coalesce(sum(so_du_khach_no), 0) AS khach_no,
       coalesce(sum(so_du_no_da_xoa), 0) AS no_da_xoa
  FROM (SELECT DISTINCT ON (phan) so_du_vi, so_du_nhan_truoc, so_du_cho_hoan,
               so_du_khach_no, so_du_no_da_xoa
          FROM public.so_nghia_vu
         WHERE clinic_id = $1::uuid AND clinic_patient_id = $2::uuid AND luc < $3
         ORDER BY phan, seq DESC) cuoi
"""


async def so_du(
    conn: asyncpg.Connection,
    *,
    clinic_id: str,
    clinic_patient_id: str,
    luc: datetime,
) -> SoDu:
    """Số dư của khách ngay trước ``luc``."""
    r = await conn.fetchrow(_SO_DU_SQL, clinic_id, clinic_patient_id, luc)
    assert r is not None
    return SoDu(
        int(r["vi"]),
        int(r["nhan_truoc"]),
        int(r["cho_hoan"]),
        int(r["khach_no"]),
        int(r["no_da_xoa"]),
    )


_VI_CAC_KHACH_SQL = """
SELECT clinic_patient_id::text AS khach, sum(so_du_vi) AS vi
  FROM (SELECT DISTINCT ON (clinic_patient_id, phan) clinic_patient_id, so_du_vi
          FROM public.so_nghia_vu
         WHERE clinic_id = $1::uuid AND clinic_patient_id::text = ANY($2::text[])
         ORDER BY clinic_patient_id, phan, seq DESC) cuoi
 GROUP BY clinic_patient_id
"""


async def vi_cac_khach(
    conn: asyncpg.Connection, clinic_id: str, khach_ids: list[str | None]
) -> dict[str, int]:
    """Ví hiện tại theo sổ của nhiều khách (để HIỂN THỊ ở quầy; > 0 mới có mặt).
    Lệnh trả bằng ví tự tính lại từ sự việc (``tai_chinh/vi.py``)."""
    ids = sorted({str(k) for k in khach_ids if k})
    rows = await conn.fetch(_VI_CAC_KHACH_SQL, clinic_id, ids) if ids else []
    return {str(r["khach"]): int(r["vi"]) for r in rows if int(r["vi"]) > 0}


#: Ví chia về từng PHẦN (lượt / liệu trình) còn tiền: ``goc`` = tiền dư sinh ra ở
#: phần ấy, ``so_tien`` = còn lại sau khi trừ số khách đã tiêu bằng ví (tiêu tiền cũ
#: trước). Cộng ``so_tien`` mọi phần của một khách đúng bằng ví của khách — cắt từng
#: phần theo ví cả khách thì hai lượt cùng hiện một số tiền. $1 = phòng khám.
VI_PHAN_SQL = """
SELECT w.phan, w.visit_id, w.clinic_patient_id, w.loai, w.luc, w.vi_khach,
       w.so_du_vi AS goc, least(w.so_du_vi, w.vi_khach - w.moi_hon) AS so_tien
  FROM (SELECT c.*,
               sum(c.so_du_vi) OVER (PARTITION BY c.clinic_patient_id) AS vi_khach,
               coalesce(sum(greatest(c.so_du_vi, 0)) OVER (
                   PARTITION BY c.clinic_patient_id
                   -- cũ / mới theo lúc tiền VÀO, không theo dòng cuối: hoàn bớt một
                   -- phần không được làm phần ấy thành "mới nhất"
                   ORDER BY c.vao_luc DESC NULLS LAST, c.phan
                   ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS moi_hon
          FROM (SELECT DISTINCT ON (clinic_patient_id, phan)
                       clinic_patient_id, phan, visit_id, so_du_vi, loai, luc,
                       max(luc) FILTER (WHERE chenh_vi > 0) OVER (
                           PARTITION BY clinic_patient_id, phan) AS vao_luc
                  FROM public.so_nghia_vu
                 WHERE clinic_id = $1::uuid
                 ORDER BY clinic_patient_id, phan, seq DESC) c) w
 WHERE w.phan <> 'vi' AND least(w.so_du_vi, w.vi_khach - w.moi_hon) > 0
"""

#: Lượt còn TIỀN THỪA TRONG VÍ (3d — thay sổ nợ chiều PHAI_TRA). Một câu hỏi — một
#: truy vấn, dùng chung cho quầy thu (kéo lượt cũ về) và việc tồn ở /hoa-don.
#: Tham số $1 = phòng khám; ghép vào truy vấn khác thì giữ $1 là phòng khám.
VI_LUOT_MO_SQL = f"""
SELECT z.visit_id, z.clinic_patient_id, z.loai, z.luc, z.so_tien
  FROM ({VI_PHAN_SQL}) z
 WHERE z.phan LIKE 'luot:%'
"""

_VI_LUOT_MO_DOC_SQL = (
    "SELECT w.visit_id::text AS visit_id, w.clinic_patient_id::text AS patient_id,"
    " w.loai, w.luc, w.so_tien, p.full_name AS ten, p.patient_code AS ma_bn,"
    " v.created_at AS luot_tao_luc, v.closed_at AS luot_dong_luc"
    " FROM (" + VI_LUOT_MO_SQL + ") w"
    " JOIN public.patient p ON p.clinic_patient_id = w.clinic_patient_id"
    " LEFT JOIN public.visit v ON v.clinic_id = $1::uuid AND v.visit_id = w.visit_id"
    " WHERE ($2::uuid IS NULL"
    "        OR public.co_so_cua_luot($1::uuid, w.visit_id) = $2::uuid)"
    # Không chọn cơ sở → không đếm lượt của cơ sở NGỪNG (như sổ nợ cũ).
    "   AND ($2::uuid IS NOT NULL OR NOT "
    + sql_cua_co_so_ngung("$1", "public.co_so_cua_luot($1::uuid, w.visit_id)")
    + ") ORDER BY w.luc DESC"
)


async def vi_theo_luot(
    conn: asyncpg.Connection, clinic_id: str, visit_ids: list[str]
) -> dict[str, int]:
    """Tiền thừa còn trong ví của từng lượt đã cho (> 0 mới có mặt) — cùng luật
    ``VI_LUOT_MO_SQL``, cho báo cáo theo khoảng ngày."""
    if not visit_ids:
        return {}
    rows = await conn.fetch(
        "SELECT w.visit_id::text AS v, sum(w.so_tien) AS so_tien FROM ("
        + VI_LUOT_MO_SQL
        + ") w WHERE w.visit_id::text = ANY($2::text[]) GROUP BY w.visit_id",
        clinic_id,
        [str(v) for v in visit_ids],
    )
    return {str(r["v"]): int(r["so_tien"]) for r in rows}


#: Lượt ĐÃ VỀ còn KHÁCH NỢ (chặng 4 — thay số dư PHAI_THU của sổ nợ cũ). Tuyền
#: chốt 22/12: chỉ lượt đã về (khách đang ở quầy chưa là nợ — "đã về" cùng luật sổ
#: nợ cũ: đã check-out, hoặc lượt của ngày trước chưa đóng); CK chờ xác minh là
#: ĐÃ TRẢ (có dòng "chờ xác minh" riêng). Thuốc / vật tư ghi doanh thu lúc thu (T1,
#: M3) nên khách nợ chỉ là dịch vụ / khám — quầy dịch vụ thu.
def sql_luot_da_ve(v: str, moc: str = "now()") -> str:
    """Lượt ``v`` (bí danh bảng visit) ĐÃ VỀ tại ``moc``: đã đóng, hoặc mở từ hôm
    trước. Khoản khách nợ chỉ thành NỢ khi lượt đã về (Tuyền chốt 22/12) — mọi màn
    nợ dùng chung."""
    return (
        f"({v}.closed_at <= {moc}"
        f" OR ({v}.created_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date"
        f" < ({moc} AT TIME ZONE 'Asia/Ho_Chi_Minh')::date)"
    )


_NO_LUOT_SQL = (
    """
SELECT c.visit_id::text AS visit_id, c.clinic_patient_id::text AS patient_id,
       c.so_du_khach_no AS so_tien, c.loai, c.luc,
       p.full_name AS ten, p.patient_code AS ma_bn, s.full_name AS nguoi,
       v.created_at AS luot_tao_luc, v.closed_at AS luot_dong_luc,
       k.id::text AS cong_no_id, k.ly_do AS ly_do_ghi_no
  FROM (SELECT DISTINCT ON (phan) visit_id, clinic_patient_id, so_du_khach_no,
               loai, luc, boi
          FROM public.so_nghia_vu
         WHERE clinic_id = $1::uuid AND phan LIKE 'luot:%'
         ORDER BY phan, seq DESC) c
  JOIN public.visit v ON v.clinic_id = $1::uuid AND v.visit_id = c.visit_id
  JOIN public.patient p ON p.clinic_patient_id = c.clinic_patient_id
  LEFT JOIN public.staff s ON s.id = c.boi
  LEFT JOIN LATERAL (
       SELECT id, ly_do FROM public.cong_no
        WHERE clinic_id = $1::uuid AND visit_id = c.visit_id
        ORDER BY ghi_luc DESC LIMIT 1) k ON true
 WHERE c.so_du_khach_no > 0
   AND """
    + sql_luot_da_ve("v")
    + """
   AND ($2::uuid IS NULL
        OR public.co_so_cua_luot($1::uuid, c.visit_id) = $2::uuid)
   -- Không chọn cơ sở → không đếm lượt của cơ sở NGỪNG (như sổ nợ cũ).
   AND ($2::uuid IS NOT NULL OR NOT """
    + sql_cua_co_so_ngung("$1", "public.co_so_cua_luot($1::uuid, c.visit_id)")
    + """)
 ORDER BY c.luc DESC
"""
)

#: Vì sao lượt đang nợ khi lễ tân không ghi lý do — theo loại dòng sổ cuối.
NHAN_NO = {
    "DAU_KY": "Nợ từ trước khi bật sổ",
    "LAM_XONG": "Đã làm, chưa thu",
    "HUY_PHIEU": "Huỷ phiếu sau khi khách về",
    "HOAN": "Hoàn tiền",
    "KHOI_PHUC_NO": "Khôi phục nợ đã xoá",
    "DOI_CHIEU": "Máy đối chiếu phát hiện",
}


async def no_luot_da_ve(
    conn: asyncpg.Connection, clinic_id: str, co_so: str | None = None
) -> list[dict[str, Any]]:
    """Các lượt đã về còn khách nợ (mọi ngày, mới nhất trước): lượt, khách,
    ``so_tien``, ``ly_do`` (của lễ tân nếu có, không thì vì sao sổ ghi),
    ``nguoi``, ``luc`` (giờ dòng sổ), ngày thật của lượt, ``cong_no_id``."""
    out: list[dict[str, Any]] = []
    for r in await conn.fetch(_NO_LUOT_SQL, clinic_id, co_so):
        d = dict(r)
        d["so_tien"] = int(d["so_tien"])
        loai = str(d["loai"])
        d["ly_do"] = d.pop("ly_do_ghi_no") or NHAN_NO.get(loai, "Đã làm, chưa thu")
        out.append(d)
    return out


#: Tổng khách nợ TẠI mốc $2 (dòng sổ trước mốc, lượt đã về tại mốc) — H6.
_KHACH_NO_TAI_SQL = (
    """
SELECT c.visit_id::text AS visit_id, c.so_du_khach_no AS so_tien
  FROM (SELECT DISTINCT ON (phan) visit_id, so_du_khach_no
          FROM public.so_nghia_vu
         -- $4: DAU_KY nạp trong kỳ vẫn tính vào số ĐẦU kỳ (M4).
         WHERE clinic_id = $1::uuid AND phan LIKE 'luot:%'
           AND (luc < $2 OR (loai = 'DAU_KY' AND luc < $4))
         ORDER BY phan, seq DESC) c
  JOIN public.visit v ON v.clinic_id = $1::uuid AND v.visit_id = c.visit_id
 WHERE c.so_du_khach_no > 0
   AND """
    # Mốc cuối kỳ của HÔM NAY là nửa đêm sắp tới: chưa tới thì tính tại bây giờ,
    # không thì khách đang ngồi ở phòng khám cũng thành "đã về còn nợ".
    + sql_luot_da_ve("v", "least($2::timestamptz, now())")
    + """
   AND ($3::uuid IS NULL
        OR public.co_so_cua_luot($1::uuid, c.visit_id) = $3::uuid)
   AND ($3::uuid IS NOT NULL OR NOT """
    + sql_cua_co_so_ngung("$1", "public.co_so_cua_luot($1::uuid, c.visit_id)")
    + """)
"""
)


async def khach_no_ky(
    conn: asyncpg.Connection,
    clinic_id: str,
    *,
    tu_luc: datetime,
    den_luc: datetime,
    co_so: str | None = None,
) -> dict[str, int]:
    """ "Khách còn nợ" ĐẦU và CUỐI kỳ [tu_luc, den_luc) — H6, đọc sổ nghĩa vụ, cùng
    luật với ``no_luot_da_ve`` nhưng tại mốc (xem ngày cũ ra đúng số ngày ấy)."""
    return {
        ten: sum((await no_luot_tai(conn, clinic_id, moc, co_so, den_luc)).values())
        for ten, moc in (("dau", tu_luc), ("cuoi", den_luc))
    }


async def no_luot_tai(
    conn: asyncpg.Connection,
    clinic_id: str,
    moc: datetime,
    co_so: str | None = None,
    dau_ky_den: datetime | None = None,
) -> dict[str, int]:
    """{lượt: khách nợ} TẠI ``moc`` — dòng sổ trước mốc (kể cả đầu kỳ nạp trước
    ``dau_ky_den``), lượt đã về tại mốc."""
    rows = await conn.fetch(_KHACH_NO_TAI_SQL, clinic_id, moc, co_so, dau_ky_den or moc)
    return {r["visit_id"]: int(r["so_tien"]) for r in rows}


async def vi_luot_mo(
    conn: asyncpg.Connection, clinic_id: str, co_so: str | None = None
) -> list[dict[str, Any]]:
    """Các lượt còn tiền thừa trong ví (mọi ngày): lượt, khách, ``so_tien``,
    ``luc`` (giờ dòng sổ), ngày thật của lượt."""
    rows = await conn.fetch(_VI_LUOT_MO_DOC_SQL, clinic_id, co_so)
    return [{**dict(r), "so_tien": int(r["so_tien"])} for r in rows]
