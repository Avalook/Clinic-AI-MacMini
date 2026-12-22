"""Báo cáo tài chính cho màn ``/bao-cao-tai-chinh``: gom ba khối và truy ngược từ một
con số xuống dòng nguồn.

Số trên màn và danh sách mở ra phải cộng khớp nhau, nên mỗi danh sách đọc đúng nguồn
của ô được bấm: dịch vụ → dòng ``so_doanh_thu`` (``bao_cao_dich_vu.DONG_SO_SQL``),
nghĩa vụ → số dư cuối theo (khách, phần) của ``so_nghia_vu`` tại cùng mốc với
``tong_hop``, tiền → ``su_viec_tien``. Danh sách có trần; ``tong`` và ``so_dong`` luôn
tính trên ĐỦ dòng, ``bi_cat`` báo khi danh sách bị cắt.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import date
from typing import Any

import asyncpg

from clinicai.api.exceptions import ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.core.tran import canh_bao_neu_day
from clinicai.permissions.can import doi_quyen
from clinicai.services.audit_labels import action_label
from clinicai.services.dich_vu_ten import ten_hien_hanh_theo_ma
from clinicai.services.phan_thu import TEN_HINH_THUC
from clinicai.services.tai_chinh.doc.bao_cao_dich_vu import (
    DONG_SO_SQL,
    KHONG_TEN,
    doanh_thu_theo_dich_vu,
)
from clinicai.services.tai_chinh.doc.da_chot import chot_chua_lam, chot_moi
from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien, su_viec_tien
from clinicai.services.tai_chinh.doc.tien_bao_cao import KHAC, tien_bao_cao
from clinicai.services.tai_chinh.doc.tong_hop import (
    QUYEN_XEM,
    khung_ky,
    tong_hop_ky,
)
from clinicai.services.tai_khoan_nhan_service import ten_cac_tai_khoan

#: Trần số dòng một danh sách truy ngược.
TRAN_DONG = 300

NHAN_LOAI_DOANH_THU = {
    "GHI_NHAN": "Ghi nhận",
    "DIEU_CHINH": "Điều chỉnh tăng",
    "GIAM_TRU": "Giảm trừ",
    "DAO": "Đảo (hoàn tác)",
}
#: Ô nghĩa vụ bấm được → cột số dư của sổ. Khoá lạ → 422, không ghép vào SQL.
O_NGHIA_VU = {
    "vi": "so_du_vi",
    "nhan_truoc": "so_du_nhan_truoc",
    "cho_hoan": "so_du_cho_hoan",
    "khach_no": "so_du_khach_no",
    "no_da_xoa": "so_du_no_da_xoa",
}
_NHAN_TIEN = {
    "THU": "Thu",
    "HUY": "Huỷ phiếu",
    "HOAN": "Hoàn tiền",
    "DOI_HINH_THUC": "Đổi hình thức",
    "DOI_TAI_KHOAN": "Đổi tài khoản",
}
#: Ô tiền bấm được → loại việc nằm trong ô (đổi hình thức nằm trong "tiền vào",
#: đúng khuôn ``o_bao_cao``).
O_TIEN = {
    "thu": frozenset({"THU", "DOI_HINH_THUC", "DOI_TAI_KHOAN"}),
    "huy": frozenset({"HUY"}),
    "hoan": frozenset({"HOAN"}),
    "thuc_thu": frozenset(_NHAN_TIEN),
}
_MOC = ("dau", "cuoi")

_DONG_DICH_VU_SQL = f"""
SELECT x.luc, x.loai, x.so_tien, x.su_kien_ten, x.ma, x.ten,
       x.visit_id::text AS visit_id, x.clinic_patient_id::text AS khach_id,
       p.full_name AS ten_khach, p.patient_code AS ma_khach,
       count(*) OVER () AS so_dong, sum(x.so_tien) OVER () AS tong
  FROM ({DONG_SO_SQL}) x
  LEFT JOIN public.patient p
    ON p.clinic_id = $1::uuid AND p.clinic_patient_id = x.clinic_patient_id
 WHERE coalesce(x.khoa_do, x.khoa_khac) = $4
 ORDER BY x.luc DESC, x.seq DESC
 LIMIT $5
"""

#: Dòng cuối mỗi (khách, phần) tại mốc ``$2`` — cùng điều kiện với
#: ``tong_hop._SO_DU_KHACH_SQL`` (DAU_KY nạp trong kỳ tính vào số đầu kỳ).
_KHACH_NGHIA_VU_SQL = """
WITH cuoi AS (
    SELECT DISTINCT ON (clinic_patient_id, phan) clinic_patient_id, phan, visit_id,
           luc, su_kien_ten, loai, {cot} AS so_du
      FROM public.so_nghia_vu
     WHERE clinic_id = $1::uuid AND (luc < $2 OR (loai = 'DAU_KY' AND luc < $3))
     ORDER BY clinic_patient_id, phan, seq DESC
), khach AS (
    SELECT clinic_patient_id, sum(so_du) AS so_tien, max(luc) AS luc,
           jsonb_agg(jsonb_build_object(
               'phan', phan, 'visit_id', visit_id, 'luc', luc, 'loai', loai,
               'su_kien', su_kien_ten, 'so_tien', so_du) ORDER BY luc DESC)
               FILTER (WHERE so_du <> 0) AS cac_phan
      FROM cuoi GROUP BY clinic_patient_id
    HAVING sum(so_du) <> 0
)
SELECT k.clinic_patient_id::text AS khach_id, p.full_name AS ten_khach,
       p.patient_code AS ma_khach, k.so_tien, k.luc, k.cac_phan::text AS cac_phan,
       count(*) OVER () AS so_dong, sum(k.so_tien) OVER () AS tong
  FROM khach k
  LEFT JOIN public.patient p
    ON p.clinic_id = $1::uuid AND p.clinic_patient_id = k.clinic_patient_id
 ORDER BY abs(k.so_tien) DESC, k.clinic_patient_id
 LIMIT $4
"""

_KHACH_LUOT_SQL = """
SELECT v.visit_id::text AS visit_id, v.clinic_patient_id::text AS khach_id,
       p.full_name AS ten_khach, p.patient_code AS ma_khach
  FROM public.visit v
  LEFT JOIN public.patient p
    ON p.clinic_id = v.clinic_id AND p.clinic_patient_id = v.clinic_patient_id
 WHERE v.clinic_id = $1::uuid AND v.visit_id::text = ANY($2::text[])
"""


def _ky(a: date, b: date) -> dict[str, str]:
    return {"tu": a.isoformat(), "den": b.isoformat()}


def _danh_sach(
    ten_bang: str, dong: Sequence[Any], *, so_dong: int, tong: int
) -> dict[str, Any]:
    if so_dong > len(dong):
        canh_bao_neu_day(ten_bang, so_dong, TRAN_DONG)
    return {
        "tong": tong,
        "so_dong": so_dong,
        "bi_cat": so_dong > len(dong),
        "dong": list(dong),
    }


@asynccontextmanager
async def _phien_doc(
    pool: asyncpg.Pool, identity: StaffIdentity
) -> AsyncIterator[asyncpg.Connection]:
    """Kết nối đã kiểm quyền, MỘT ảnh chụp dữ liệu: người đưa tin ghi sổ giữa hai câu
    đọc thì tổng theo dịch vụ sẽ lệch tổng doanh thu một nhịp."""
    async with pool.acquire() as conn:
        await doi_quyen(conn, identity, QUYEN_XEM)
        async with conn.transaction(isolation="repeatable_read", readonly=True):
            yield conn


async def bao_cao_tai_chinh(
    pool: asyncpg.Pool, identity: StaffIdentity, *, tu: object, den: object
) -> dict[str, Any]:
    """Ba khối + phép cân (``tong_hop_ky``), doanh thu từng dịch vụ, tiền theo hình
    thức / tài khoản."""
    tu_luc, den_luc, a, b = khung_ky(tu, den)
    async with _phien_doc(pool, identity) as conn:
        cid = identity.clinic_id
        kq = await tong_hop_ky(conn, cid, tu=tu_luc, den=den_luc)
        dv = await doanh_thu_theo_dich_vu(conn, clinic_id=cid, tu=tu_luc, den=den_luc)
        ds = await su_viec_tien(conn, clinic_id=cid, tu=tu_luc, den=den_luc)
        ten_tk = await ten_cac_tai_khoan(conn, cid)
    tien = tien_bao_cao(ds, tu=a, den=b, ten_tai_khoan=ten_tk)
    return {
        **_ky(a, b),
        **kq,
        "theo_dich_vu": dv,
        "khop_dich_vu": sum(d["thuan"] for d in dv) == kq["doanh_thu"]["tong"]["thuan"],
        "theo_hinh_thuc": tien["theo_hinh_thuc"],
        "theo_tai_khoan": tien["theo_tai_khoan"],
    }


async def bao_cao_da_chot(
    pool: asyncpg.Pool, identity: StaffIdentity, *, tu: object, den: object
) -> dict[str, Any]:
    """Chốt mới trong kỳ và đã chốt chưa làm (bây giờ) — hai số KHÔNG phải doanh thu."""
    tu_luc, den_luc, a, b = khung_ky(tu, den)
    async with _phien_doc(pool, identity) as conn:
        moi = await chot_moi(conn, identity.clinic_id, tu=tu_luc, den=den_luc)
        chua = await chot_chua_lam(conn, identity.clinic_id)
    return {**_ky(a, b), "chot_moi": moi, "chua_lam": chua}


async def dong_cua_dich_vu(
    pool: asyncpg.Pool, identity: StaffIdentity, *, tu: object, den: object, khoa: str
) -> dict[str, Any]:
    """Các dòng sổ doanh thu của một dịch vụ trong kỳ. Khoá lạ → danh sách rỗng."""
    tu_luc, den_luc, _, _ = khung_ky(tu, den)
    khoa = khoa.replace("\x00", "")  # Postgres từ chối ký tự NUL → sẽ thành 500
    async with _phien_doc(pool, identity) as conn:
        rows = await conn.fetch(
            _DONG_DICH_VU_SQL, identity.clinic_id, tu_luc, den_luc, khoa, TRAN_DONG
        )
        ten = await ten_hien_hanh_theo_ma(
            conn, identity.clinic_id, [r["ma"] for r in rows]
        )
    dong = [
        {
            "luc": r["luc"],
            "loai": r["loai"],
            "nhan": NHAN_LOAI_DOANH_THU.get(r["loai"], r["loai"]),
            "so_tien": int(r["so_tien"]),
            "su_kien": action_label(r["su_kien_ten"]) if r["su_kien_ten"] else None,
            "visit_id": r["visit_id"],
            "khach_id": r["khach_id"],
            "ten_khach": r["ten_khach"],
            "ma_khach": r["ma_khach"],
        }
        for r in rows
    ]
    dau = rows[0] if rows else None
    return {
        "ten": (ten.get(dau["ma"] or "") or dau["ten"] or KHONG_TEN) if dau else None,
        **_danh_sach(
            "tai_chinh.dong_dich_vu",
            dong,
            so_dong=int(dau["so_dong"]) if dau else 0,
            tong=int(dau["tong"]) if dau else 0,
        ),
    }


def _nhan_phan(phan: str) -> str:
    if phan == "vi":
        return "Ví của khách"
    return "Liệu trình" if phan.startswith("lieu_trinh:") else "Lượt khám"


def _phan_nghia_vu(raw: str) -> list[dict[str, Any]]:
    return [
        {
            "nguon": _nhan_phan(str(x["phan"])),
            "visit_id": x["visit_id"],
            "luc": x["luc"],
            "su_kien": "Số đầu kỳ"
            if x["loai"] == "DAU_KY"
            else (action_label(x["su_kien"]) if x["su_kien"] else None),
            "so_tien": int(x["so_tien"]),
        }
        for x in json.loads(raw)
    ]


async def khach_nghia_vu(
    pool: asyncpg.Pool,
    identity: StaffIdentity,
    *,
    tu: object,
    den: object,
    o: str,
    moc: str,
) -> dict[str, Any]:
    """Khách đang có số dư ở một ô nghĩa vụ, tại đầu hoặc cuối kỳ."""
    if o not in O_NGHIA_VU or moc not in _MOC:
        raise ValidationError("Không có ô nghĩa vụ này.")
    tu_luc, den_luc, _, _ = khung_ky(tu, den)
    luc = tu_luc if moc == "dau" else den_luc
    async with _phien_doc(pool, identity) as conn:
        rows = await conn.fetch(
            _KHACH_NGHIA_VU_SQL.format(cot=O_NGHIA_VU[o]),
            identity.clinic_id,
            luc,
            den_luc,
            TRAN_DONG,
        )
    dong = [
        {
            "khach_id": r["khach_id"],
            "ten_khach": r["ten_khach"],
            "ma_khach": r["ma_khach"],
            "so_tien": int(r["so_tien"]),
            "luc": r["luc"],
            "cac_phan": _phan_nghia_vu(r["cac_phan"]),
        }
        for r in rows
    ]
    return _danh_sach(
        "tai_chinh.khach_nghia_vu",
        dong,
        so_dong=int(rows[0]["so_dong"]) if rows else 0,
        tong=int(rows[0]["tong"]) if rows else 0,
    )


def _loc_tien(
    ds: Sequence[SuViecTien], o: str, hinh_thuc: str | None, tai_khoan: str | None
) -> list[SuViecTien]:
    """Các việc tiền nằm trong ô được bấm. ``tai_khoan`` rỗng = chuyển khoản chưa rõ
    tài khoản. Thuần."""
    return [
        s
        for s in ds
        if s.loai in O_TIEN[o]
        and (hinh_thuc is None or (s.hinh_thuc or KHAC) == hinh_thuc)
        and (
            tai_khoan is None
            or (s.hinh_thuc == "TRANSFER" and (s.tai_khoan_id or "") == tai_khoan)
        )
    ]


def _dong_tien(
    s: SuViecTien, khach: Mapping[str, Mapping[str, Any]], ten_tk: Mapping[str, str]
) -> dict[str, Any]:
    k = khach.get(s.visit_id or "") or {}
    return {
        "luc": s.luc,
        "loai": s.loai,
        "nhan": _NHAN_TIEN[s.loai],
        "so_tien": s.so_tien,
        "hinh_thuc": TEN_HINH_THUC.get(s.hinh_thuc or KHAC, "Khác (dữ liệu cũ)"),
        "tai_khoan": ten_tk.get(s.tai_khoan_id or ""),
        "phieu_id": s.payment_cycle_id,
        "visit_id": s.visit_id,
        "khach_id": k.get("khach_id"),
        "ten_khach": k.get("ten_khach"),
        "ma_khach": k.get("ma_khach"),
    }


async def dong_cua_o_tien(
    pool: asyncpg.Pool,
    identity: StaffIdentity,
    *,
    tu: object,
    den: object,
    o: str,
    hinh_thuc: str | None = None,
    tai_khoan: str | None = None,
) -> dict[str, Any]:
    """Các khoản tiền vào / ra của một ô tiền (có dấu)."""
    if o not in O_TIEN:
        raise ValidationError("Không có ô tiền này.")
    tu_luc, den_luc, _, _ = khung_ky(tu, den)
    async with _phien_doc(pool, identity) as conn:
        cid = identity.clinic_id
        tat_ca = await su_viec_tien(conn, clinic_id=cid, tu=tu_luc, den=den_luc)
        ds = sorted(
            _loc_tien(tat_ca, o, hinh_thuc, tai_khoan),
            key=lambda s: (s.luc, s.payment_cycle_id),
            reverse=True,
        )
        hien = ds[:TRAN_DONG]
        luot = sorted({s.visit_id for s in hien if s.visit_id})
        khach = {r["visit_id"]: r for r in await conn.fetch(_KHACH_LUOT_SQL, cid, luot)}
        ten_tk = await ten_cac_tai_khoan(conn, cid)
    return _danh_sach(
        "tai_chinh.dong_tien",
        [_dong_tien(s, khach, ten_tk) for s in hien],
        so_dong=len(ds),
        tong=sum(s.so_tien for s in ds),
    )


__all__ = [
    "O_NGHIA_VU",
    "O_TIEN",
    "TRAN_DONG",
    "bao_cao_da_chot",
    "bao_cao_tai_chinh",
    "dong_cua_dich_vu",
    "dong_cua_o_tien",
    "khach_nghia_vu",
]
