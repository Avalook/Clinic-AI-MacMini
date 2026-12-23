"""Tổng hợp tài chính một kỳ: ba khối + phương trình cân (kế hoạch 4.7, chặng 4).

MỘT hàm (``tong_hop_ky``) cho cửa ``GET /api/v1/tai-chinh/tong-hop`` và máy canh
đêm (``canh_gac_tai_chinh``) — hai nơi không tự cộng lại.

Phương trình cân của từng khách (kế hoạch 4.6): Thực thu ròng = Doanh thu thuần
− ΔNợ đã xoá + Δ(ví + nhận trước + chờ hoàn) − ΔKhách nợ.
Mỗi khách tự cân; tổng phòng khám là tổng các khách. Lệch ở khách nào = có đường
ghi tiền / doanh thu / nghĩa vụ đang thiếu sự kiện — đúng thứ máy canh phải báo.

Số dư nghĩa vụ ở đây là SỔ THÔ (mọi phần, kể cả lượt chưa về) vì phương trình cần
đủ sổ. "Khách còn nợ" để hiện cho người là luật khác (chỉ lượt đã về —
``nghia_vu.no_luot_da_ve`` / ``khach_no_ky``).

Toàn phòng khám, không chia cơ sở / ca: ví của khách không thuộc cơ sở nào nên
phương trình theo cơ sở không khép; luật ca chờ Tuyền chốt (kế hoạch 6, 1c).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import astuple
from datetime import date, datetime, time, timedelta
from typing import Any

import asyncpg

from clinicai.api.exceptions import ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import CLINIC_TZ, doc_ngay_xem, hom_nay_vn
from clinicai.core.tran import canh_bao_neu_day
from clinicai.permissions.can import doi_quyen
from clinicai.services.tai_chinh.doc.doanh_thu import doanh_thu_ky
from clinicai.services.tai_chinh.doc.dong_tien import su_viec_tien
from clinicai.services.tai_chinh.doc.nghia_vu import SoDu
from clinicai.services.tai_chinh.doc.tien_bao_cao import o_bao_cao
from clinicai.services.tai_chinh.doc.tong_dong_tien import gom
from clinicai.services.tai_chinh.doc.viec_thieu import chua_vao_so, tinh_trang_so

#: Khoá cho tiền không gắn lượt / khách (bán lẻ không lượt) — vẫn vào phép cân.
KHONG_RO = "khong_ro"
#: Trần danh sách khách lệch trả về (tổng lệch vẫn đủ).
TRAN_LECH = 50

_KHONG = SoDu(0, 0, 0, 0, 0)

_SO_DU_KHACH_SQL = """
SELECT clinic_patient_id::text AS khach,
       sum(so_du_vi) AS vi, sum(so_du_nhan_truoc) AS nhan_truoc,
       sum(so_du_cho_hoan) AS cho_hoan, sum(so_du_khach_no) AS khach_no,
       sum(so_du_no_da_xoa) AS no_da_xoa
  FROM (SELECT DISTINCT ON (clinic_patient_id, phan) clinic_patient_id,
               so_du_vi, so_du_nhan_truoc, so_du_cho_hoan, so_du_khach_no,
               so_du_no_da_xoa
          FROM public.so_nghia_vu
         -- DAU_KY nạp trong kỳ là số ĐẦU kỳ, không phải phát sinh (M4).
         WHERE clinic_id = $1::uuid AND (luc < $2 OR (loai = 'DAU_KY' AND luc < $3))
         ORDER BY clinic_patient_id, phan, seq DESC) cuoi
 GROUP BY clinic_patient_id
"""

_DOANH_THU_KHACH_SQL = """
SELECT clinic_patient_id::text AS khach, sum(so_tien) AS tien
  FROM public.so_doanh_thu
 WHERE clinic_id = $1::uuid AND luc >= $2 AND luc < $3 AND loai <> 'DAU_KY'
 GROUP BY clinic_patient_id
"""

#: Chuyển khoản đang CHỜ xác minh tại giờ ``$2``: sổ nghĩa vụ đã coi là đã trả
#: (không tính nợ) mà tiền chưa vào dòng tiền. Phần tiền mặt của lần trả trộn đã vào
#: dòng tiền từ lúc lập (``dong_tien.tien_mat_truoc``) nên không tính ở đây.
_CK_CHO_SQL = """
SELECT v.clinic_patient_id::text AS khach, sum(pc.amount - coalesce((
           SELECT sum(x.so_tien) FILTER (WHERE x.hinh_thuc = 'CASH')
             FROM public.payment_cycle_phan x
            WHERE x.clinic_id = pc.clinic_id AND x.cycle_id = pc.payment_cycle_id
           HAVING count(*) > 1), 0)) AS tien
  FROM public.payment_cycle pc
  LEFT JOIN public.visit v
    ON v.clinic_id = pc.clinic_id AND v.visit_id = pc.visit_id
 WHERE pc.clinic_id = $1::uuid AND pc.created_at < $2
   AND (pc.status = 'PENDING_VERIFICATION' OR pc.paid_at >= $2
        OR (pc.status = 'CANCELLED' AND pc.closed_at >= $2))
 GROUP BY v.clinic_patient_id
"""

_KHACH_CUA_LUOT_SQL = """
SELECT visit_id::text AS visit_id, clinic_patient_id::text AS khach
  FROM public.visit
 WHERE clinic_id = $1::uuid AND visit_id::text = ANY($2::text[])
"""

_TEN_KHACH_SQL = """
SELECT clinic_patient_id::text AS khach, full_name, patient_code
  FROM public.patient
 WHERE clinic_id = $1::uuid AND clinic_patient_id::text = ANY($2::text[])
"""


def giu_ho(s: SoDu) -> int:
    """Tiền phòng khám đang giữ của khách: ví + nhận trước + chờ hoàn."""
    return s.vi + s.nhan_truoc + s.cho_hoan


def lech_khach(tien: int, dt: int, dau: SoDu, cuoi: SoDu) -> int:
    """Tiền ròng − vế phải phương trình cân của MỘT khách. 0 = cân. Thuần."""
    ve_phai = (
        dt
        - (cuoi.no_da_xoa - dau.no_da_xoa)
        + (giu_ho(cuoi) - giu_ho(dau))
        - (cuoi.khach_no - dau.khach_no)
    )
    return tien - ve_phai


def can_theo_khach(
    tien: Mapping[str, int],
    dt: Mapping[str, int],
    dau: Mapping[str, SoDu],
    cuoi: Mapping[str, SoDu],
) -> dict[str, int]:
    """{khách: lệch ≠ 0}. Khách xuất hiện ở bất kỳ khối nào đều được xét. Thuần."""
    out: dict[str, int] = {}
    for k in set(tien) | set(dt) | set(dau) | set(cuoi):
        lech = lech_khach(
            tien.get(k, 0), dt.get(k, 0), dau.get(k, _KHONG), cuoi.get(k, _KHONG)
        )
        if lech:
            out[k] = lech
    return out


def cong_so_du(ds: Iterable[SoDu]) -> SoDu:
    """Cộng số dư nhiều khách. Thuần."""
    tong = [0, 0, 0, 0, 0]
    for s in ds:
        tong = [a + b for a, b in zip(tong, astuple(s), strict=True)]
    return SoDu(*tong)


def so_du_dict(s: SoDu) -> dict[str, int]:
    return {
        "vi": s.vi,
        "nhan_truoc": s.nhan_truoc,
        "cho_hoan": s.cho_hoan,
        "khach_no": s.khach_no,
        "no_da_xoa": s.no_da_xoa,
    }


async def _so_du_cac_khach(
    conn: asyncpg.Connection, clinic_id: str, moc: datetime, dau_ky_den: datetime
) -> dict[str, SoDu]:
    rows = await conn.fetch(_SO_DU_KHACH_SQL, clinic_id, moc, dau_ky_den)
    return {
        r["khach"]: SoDu(
            int(r["vi"]),
            int(r["nhan_truoc"]),
            int(r["cho_hoan"]),
            int(r["khach_no"]),
            int(r["no_da_xoa"]),
        )
        for r in rows
    }


async def _tien_cac_khach(
    conn: asyncpg.Connection, clinic_id: str, tu: datetime, den: datetime
) -> tuple[dict[str, int], dict[str, int]]:
    """({khách: tiền ròng}, ô tiền của cả kỳ)."""
    ds = await su_viec_tien(conn, clinic_id=clinic_id, tu=tu, den=den)
    luot = sorted({s.visit_id for s in ds if s.visit_id})
    khach_cua = {
        r["visit_id"]: r["khach"]
        for r in await conn.fetch(_KHACH_CUA_LUOT_SQL, clinic_id, luot)
    }
    tien: dict[str, int] = defaultdict(int)
    for s in ds:
        tien[khach_cua.get(s.visit_id or "", KHONG_RO)] += s.so_tien
    return dict(tien), o_bao_cao(gom(ds))


async def _ba_khoi(
    conn: asyncpg.Connection, clinic_id: str, tu: datetime, den: datetime
) -> tuple[
    dict[str, int], dict[str, int], dict[str, int], dict[str, SoDu], dict[str, SoDu]
]:
    """(tiền theo khách, ô tiền kỳ, doanh thu theo khách, số dư đầu, số dư cuối).
    Tiền theo khách dùng để CÂN: tiền đã vào + phần CK chờ tăng thêm trong kỳ."""
    tien, o_tien = await _tien_cac_khach(conn, clinic_id, tu, den)
    for moc, dau_am in ((den, 1), (tu, -1)):
        for r in await conn.fetch(_CK_CHO_SQL, clinic_id, moc):
            k = r["khach"] or KHONG_RO
            tien[k] = tien.get(k, 0) + dau_am * int(r["tien"])
    dt = {
        r["khach"]: int(r["tien"])
        for r in await conn.fetch(_DOANH_THU_KHACH_SQL, clinic_id, tu, den)
    }
    dau = await _so_du_cac_khach(conn, clinic_id, tu, den)
    cuoi = await _so_du_cac_khach(conn, clinic_id, den, den)
    return tien, o_tien, dt, dau, cuoi


async def lech_cac_khach(
    conn: asyncpg.Connection, clinic_id: str, *, tu: datetime, den: datetime
) -> dict[str, int]:
    """{khách: lệch ≠ 0} của kỳ — ĐỦ, không cắt (máy canh, test)."""
    tien, _, dt, dau, cuoi = await _ba_khoi(conn, clinic_id, tu, den)
    return can_theo_khach(tien, dt, dau, cuoi)


async def moc_bat_so(conn: asyncpg.Connection, clinic_id: str) -> datetime | None:
    """Giờ phòng khám bật sổ doanh thu / nghĩa vụ (M4)."""
    moc: datetime | None = await conn.fetchval(
        "SELECT bat_dau FROM public.tai_chinh_moc WHERE clinic_id = $1::uuid", clinic_id
    )
    return moc


async def lech_tu_moc(
    conn: asyncpg.Connection, clinic_id: str, *, tu: datetime, den: datetime
) -> dict[str, int]:
    """``lech_cac_khach``, nhưng chỉ cân phần SAU khi bật sổ. Trước mốc có tiền mà
    không có sổ doanh thu — cân cả kỳ thì khách nào của ngày cũ cũng thành "lệch"."""
    tu = max(tu, await moc_bat_so(conn, clinic_id) or tu)
    return await lech_cac_khach(conn, clinic_id, tu=tu, den=den) if tu < den else {}


async def tong_hop_ky(
    conn: asyncpg.Connection, clinic_id: str, *, tu: datetime, den: datetime
) -> dict[str, Any]:
    """Ba khối của kỳ ``[tu, den)`` + khối ``can``. Khoảng rỗng → mọi số 0.
    ``so_tu`` = giờ bật sổ khi kỳ có phần trước đó (màn phải nói rõ), còn lại None."""
    tien, o_tien, dt, dau, cuoi = await _ba_khoi(conn, clinic_id, tu, den)
    moc = await moc_bat_so(conn, clinic_id)
    so_tu = moc if moc is not None and tu < moc else None
    lech = (
        await lech_tu_moc(conn, clinic_id, tu=tu, den=den)
        if so_tu
        else can_theo_khach(tien, dt, dau, cuoi)
    )
    chua = await chua_vao_so(conn, clinic_id, den)
    tinh_trang = tinh_trang_so(len(lech), chua)
    ds = sorted(lech.items(), key=lambda kv: (-abs(kv[1]), kv[0]))[:TRAN_LECH]
    canh_bao_neu_day("tai_chinh.tong_hop.lech", len(lech), TRAN_LECH)
    ten = {
        r["khach"]: r
        for r in await conn.fetch(_TEN_KHACH_SQL, clinic_id, [k for k, _ in ds])
    }
    return {
        "so_tu": so_tu,
        "dong_tien": o_tien,
        "doanh_thu": await doanh_thu_ky(conn, clinic_id=clinic_id, tu=tu, den=den),
        "nghia_vu": {
            "dau": so_du_dict(cong_so_du(dau.values())),
            "cuoi": so_du_dict(cong_so_du(cuoi.values())),
        },
        "can": {
            "khop": tinh_trang in ("KHOP", "DANG_CHO"),
            "tinh_trang": tinh_trang,
            "chua_vao_so": chua,
            "tong_lech": sum(lech.values()),
            "so_khach_lech": len(lech),
            "khach_lech": [
                {
                    "khach_id": None if k == KHONG_RO else k,
                    "ten_khach": (ten.get(k) or {}).get("full_name"),
                    "ma_khach": (ten.get(k) or {}).get("patient_code"),
                    "lech": v,
                }
                for k, v in ds
            ],
        },
    }


#: Sổ của CẢ phòng khám, kèm tên khách lệch → "Xem tài chính đầy đủ" (Quản lý có
#: sẵn). Không dùng ``report.view``: lễ tân có quyền ấy để xem báo cáo cuối ngày.
QUYEN_XEM = "accounting.finance.full"
#: Khoảng dài nhất một lần đọc (ngày) — đọc dòng tiền cả phòng khám trong khung.
TRAN_NGAY = 92


def khung_ky(tu: object, den: object) -> tuple[datetime, datetime, date, date]:
    """Ngày người gửi → khung giờ VN [tu 00:00, den+1 00:00). Rác / rỗng = hôm nay
    (không ném); ``tu > den`` hoặc quá ``TRAN_NGAY`` ngày → 422 câu tiếng Việt."""
    a = doc_ngay_xem(tu) or hom_nay_vn()
    b = doc_ngay_xem(den) or a
    if a > b:
        raise ValidationError("Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.")
    if (b - a).days + 1 > TRAN_NGAY:
        raise ValidationError(f"Chỉ xem tối đa {TRAN_NGAY} ngày một lần.")
    return (
        datetime.combine(a, time(0), CLINIC_TZ),
        datetime.combine(b + timedelta(days=1), time(0), CLINIC_TZ),
        a,
        b,
    )


async def tong_hop_tai_chinh(
    pool: asyncpg.Pool, identity: StaffIdentity, *, tu: object, den: object
) -> dict[str, Any]:
    """Cửa ``GET /tai-chinh/tong-hop``: quyền cắt ở máy chủ (``QUYEN_XEM``)."""
    tu_luc, den_luc, a, b = khung_ky(tu, den)
    async with pool.acquire() as conn:
        await doi_quyen(conn, identity, QUYEN_XEM)
        kq = await tong_hop_ky(conn, identity.clinic_id, tu=tu_luc, den=den_luc)
    return {"tu": a.isoformat(), "den": b.isoformat(), **kq}


__all__ = [
    "KHONG_RO",
    "QUYEN_XEM",
    "TRAN_NGAY",
    "khung_ky",
    "tong_hop_tai_chinh",
    "TRAN_LECH",
    "can_theo_khach",
    "cong_so_du",
    "giu_ho",
    "lech_cac_khach",
    "lech_khach",
    "lech_tu_moc",
    "so_du_dict",
    "tong_hop_ky",
]
