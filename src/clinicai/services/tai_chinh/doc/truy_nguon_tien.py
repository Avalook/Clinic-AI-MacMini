"""Truy ngược một ô TIỀN của Báo cáo tài chính xuống từng khoản vào / ra — cùng nguồn
``su_viec_tien`` với bảng theo hình thức, tài khoản và thu ngân."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import asyncpg

from clinicai.api.exceptions import ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.services.phan_thu import TEN_HINH_THUC
from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien, su_viec_tien
from clinicai.services.tai_chinh.doc.phien_doc import (
    TRAN_DONG,
    goi_danh_sach,
    phien_doc,
)
from clinicai.services.tai_chinh.doc.theo_thu_ngan import (
    nguoi_cua,
    nguoi_thu_cac_phieu,
)
from clinicai.services.tai_chinh.doc.tien_bao_cao import KHAC
from clinicai.services.tai_chinh.doc.tong_hop import khung_ky
from clinicai.services.tai_khoan_nhan_service import ten_cac_tai_khoan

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
    "ra": frozenset({"HUY", "HOAN"}),
    "thuc_thu": frozenset(_NHAN_TIEN),
}

_KHACH_LUOT_SQL = """
SELECT v.visit_id::text AS visit_id, v.clinic_patient_id::text AS khach_id,
       p.full_name AS ten_khach, p.patient_code AS ma_khach
  FROM public.visit v
  LEFT JOIN public.patient p
    ON p.clinic_id = v.clinic_id AND p.clinic_patient_id = v.clinic_patient_id
 WHERE v.clinic_id = $1::uuid AND v.visit_id::text = ANY($2::text[])
"""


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
        "phieu_hoan_id": s.refund_id,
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
    loai: str | None = None,
    nguoi: str | None = None,
) -> dict[str, Any]:
    """Các khoản tiền vào / ra của một ô tiền (có dấu). ``loai`` dich_vu | thuoc;
    ``nguoi`` = ô của một thu ngân (rỗng = không rõ người)."""
    if o not in O_TIEN:
        raise ValidationError("Không có ô tiền này.")
    tu_luc, den_luc, _, _ = khung_ky(tu, den)
    async with phien_doc(pool, identity) as conn:
        cid = identity.clinic_id
        tat_ca = await su_viec_tien(conn, clinic_id=cid, tu=tu_luc, den=den_luc)
        if loai is not None:
            tat_ca = [s for s in tat_ca if s.kind == loai]
        if nguoi is not None:
            thu = await nguoi_thu_cac_phieu(conn, cid, tat_ca)
            tat_ca = [s for s in tat_ca if (nguoi_cua(s, thu) or "") == nguoi]
        ds = sorted(
            _loc_tien(tat_ca, o, hinh_thuc, tai_khoan),
            key=lambda s: (s.luc, s.payment_cycle_id),
            reverse=True,
        )
        hien = ds[:TRAN_DONG]
        luot = sorted({s.visit_id for s in hien if s.visit_id})
        khach = {r["visit_id"]: r for r in await conn.fetch(_KHACH_LUOT_SQL, cid, luot)}
        ten_tk = await ten_cac_tai_khoan(conn, cid)
    return goi_danh_sach(
        "tai_chinh.dong_tien",
        [_dong_tien(s, khach, ten_tk) for s in hien],
        so_dong=len(ds),
        tong=sum(s.so_tien for s in ds),
    )


__all__ = ["O_TIEN", "dong_cua_o_tien"]
