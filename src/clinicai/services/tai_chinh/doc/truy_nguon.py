"""Báo cáo tài chính cho màn ``/bao-cao-tai-chinh``: gom ba khối và truy ngược từ một
con số xuống dòng nguồn.

Số trên màn và danh sách mở ra phải cộng khớp nhau, nên mỗi danh sách đọc đúng nguồn
của ô được bấm: dịch vụ → dòng ``so_doanh_thu`` (``bao_cao_dich_vu.DONG_SO_SQL``),
nghĩa vụ → số dư cuối theo (khách, phần) của ``so_nghia_vu`` tại cùng mốc với
``tong_hop``, tiền → ``su_viec_tien`` (``truy_nguon_tien``). Danh sách có trần;
``tong`` và ``so_dong`` luôn tính trên ĐỦ dòng, ``bi_cat`` báo khi danh sách bị cắt.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date
from typing import Any

import asyncpg

from clinicai.api.exceptions import ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.services.audit_labels import action_label
from clinicai.services.dich_vu_ten import ten_hien_hanh_theo_ma
from clinicai.services.so_no_service import PHAI_THU, doc_so_no_ky
from clinicai.services.tai_chinh.doc.bao_cao_dich_vu import (
    DONG_SO_SQL,
    KHONG_TEN,
    doanh_thu_theo_dich_vu,
)
from clinicai.services.tai_chinh.doc.da_chot import chot_chua_lam, chot_moi
from clinicai.services.tai_chinh.doc.doanh_thu import NHOM
from clinicai.services.tai_chinh.doc.dong_tien import su_viec_tien
from clinicai.services.tai_chinh.doc.gia_goc import (
    DONG_GIA_GOC_SQL,
    O_DOANH_THU,
    gia_goc_ky,
)
from clinicai.services.tai_chinh.doc.phien_doc import (
    TRAN_DONG,
    goi_danh_sach,
    phien_doc,
)
from clinicai.services.tai_chinh.doc.theo_thu_ngan import doc_bang_thu_ngan
from clinicai.services.tai_chinh.doc.tien_bao_cao import tien_bao_cao
from clinicai.services.tai_chinh.doc.tong_hop import khung_ky, tong_hop_ky
from clinicai.services.tai_khoan_nhan_service import ten_cac_tai_khoan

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
_MOC = ("dau", "cuoi")


def _sql_dong_doanh_thu(nguon: str, cot: str, loc: str) -> str:
    """Danh sách dòng của ``nguon``, số tiền lấy cột ``cot``. Cả ba tham số là hằng
    trong mã, không bao giờ là chữ người dùng gửi ($4 mới là chữ ấy)."""
    return f"""
SELECT x.luc, x.loai, x.{cot} AS so_tien, x.su_kien_ten, x.ma, x.ten,
       x.visit_id::text AS visit_id, x.clinic_patient_id::text AS khach_id,
       p.full_name AS ten_khach, p.patient_code AS ma_khach,
       count(*) OVER () AS so_dong, sum(x.{cot}) OVER () AS tong
  FROM ({nguon}) x
  LEFT JOIN public.patient p
    ON p.clinic_id = $1::uuid AND p.clinic_patient_id = x.clinic_patient_id
 WHERE {loc}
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


def _ky(a: date, b: date) -> dict[str, str]:
    return {"tu": a.isoformat(), "den": b.isoformat()}


async def bao_cao_tai_chinh(
    pool: asyncpg.Pool, identity: StaffIdentity, *, tu: object, den: object
) -> dict[str, Any]:
    """Ba khối + phép cân (``tong_hop_ky``), giá gốc / giảm giá / trả lại, doanh thu
    từng dịch vụ, tiền theo hình thức / tài khoản / thu ngân, nợ thu được."""
    tu_luc, den_luc, a, b = khung_ky(tu, den)
    async with phien_doc(pool, identity) as conn:
        cid = identity.clinic_id
        kq = await tong_hop_ky(conn, cid, tu=tu_luc, den=den_luc)
        gia_goc = await gia_goc_ky(conn, clinic_id=cid, tu=tu_luc, den=den_luc)
        dv = await doanh_thu_theo_dich_vu(conn, clinic_id=cid, tu=tu_luc, den=den_luc)
        ds = await su_viec_tien(conn, clinic_id=cid, tu=tu_luc, den=den_luc)
        ten_tk = await ten_cac_tai_khoan(conn, cid)
        thu_ngan = await doc_bang_thu_ngan(conn, cid, ds, ten_tk)
        # Cùng hàm với dòng "Nợ thu được" của báo cáo cuối ngày (một câu hỏi một hàm).
        no = await doc_so_no_ky(conn, cid, tu_luc=tu_luc, den_luc=den_luc)
    tien = tien_bao_cao(ds, tu=a, den=b, ten_tai_khoan=ten_tk)
    no_thu = no[PHAI_THU]["thu"]
    return {
        **_ky(a, b),
        **kq,
        "gia_goc": gia_goc,
        "theo_thu_ngan": thu_ngan,
        "no_thu_duoc": no_thu["tien_mat"] + no_thu["chuyen_khoan"],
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
    async with phien_doc(pool, identity) as conn:
        moi = await chot_moi(conn, identity.clinic_id, tu=tu_luc, den=den_luc)
        chua = await chot_chua_lam(conn, identity.clinic_id)
    return {**_ky(a, b), "chot_moi": moi, "chua_lam": chua}


async def dong_cua_dich_vu(
    pool: asyncpg.Pool, identity: StaffIdentity, *, tu: object, den: object, khoa: str
) -> dict[str, Any]:
    """Các dòng sổ doanh thu của một dịch vụ trong kỳ. Khoá lạ → danh sách rỗng."""
    khoa = khoa.replace("\x00", "")  # Postgres từ chối ký tự NUL → sẽ thành 500
    sql = _sql_dong_doanh_thu(
        DONG_SO_SQL, "so_tien", "coalesce(x.khoa_do, x.khoa_khac) = $4"
    )
    return await _dong_doanh_thu(pool, identity, tu=tu, den=den, sql=sql, loc=khoa)


async def dong_cua_o_doanh_thu(
    pool: asyncpg.Pool,
    identity: StaffIdentity,
    *,
    tu: object,
    den: object,
    o: str,
    nhom: str = "",
) -> dict[str, Any]:
    """Các dòng cộng ra một ô giá gốc / giảm giá / trả lại / thuần. ``nhom`` rỗng =
    mọi nhóm."""
    if o not in O_DOANH_THU or (nhom and nhom not in NHOM):
        raise ValidationError("Không có ô doanh thu này.")
    cot = O_DOANH_THU[o]
    sql = _sql_dong_doanh_thu(
        DONG_GIA_GOC_SQL, cot, f"($4 = '' OR x.nhom = $4) AND x.{cot} <> 0"
    )
    kq = await _dong_doanh_thu(pool, identity, tu=tu, den=den, sql=sql, loc=nhom)
    return {**kq, "ten": None}


async def _dong_doanh_thu(
    pool: asyncpg.Pool,
    identity: StaffIdentity,
    *,
    tu: object,
    den: object,
    sql: str,
    loc: str,
) -> dict[str, Any]:
    tu_luc, den_luc, _, _ = khung_ky(tu, den)
    async with phien_doc(pool, identity) as conn:
        rows = await conn.fetch(
            sql, identity.clinic_id, tu_luc, den_luc, loc, TRAN_DONG
        )
        ten = await ten_hien_hanh_theo_ma(
            conn, identity.clinic_id, [r["ma"] for r in rows]
        )

    def ten_dv(r: Mapping[str, Any]) -> str:
        return str(ten.get(r["ma"] or "") or r["ten"] or KHONG_TEN)

    dong = [
        {
            "luc": r["luc"],
            "loai": r["loai"],
            "nhan": NHAN_LOAI_DOANH_THU.get(r["loai"], r["loai"]),
            "dich_vu": ten_dv(r),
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
        "ten": ten_dv(dau) if dau else None,
        **goi_danh_sach(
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
    async with phien_doc(pool, identity) as conn:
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
    return goi_danh_sach(
        "tai_chinh.khach_nghia_vu",
        dong,
        so_dong=int(rows[0]["so_dong"]) if rows else 0,
        tong=int(rows[0]["tong"]) if rows else 0,
    )


__all__ = [
    "O_NGHIA_VU",
    "bao_cao_da_chot",
    "bao_cao_tai_chinh",
    "dong_cua_dich_vu",
    "dong_cua_o_doanh_thu",
    "khach_nghia_vu",
]
