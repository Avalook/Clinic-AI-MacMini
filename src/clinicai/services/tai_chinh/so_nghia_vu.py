"""Ghi sổ nghĩa vụ — MỘT chỗ ghi (kế hoạch tài chính mục 4.1, 4.5).

Khuôn sổ doanh thu: tính số dư HIỆN TẠI của các phần bị chạm (``nghia_vu.py``), so
với dòng cuối từng phần trong sổ, khác thì thêm một dòng chênh ở giờ sự kiện.
Postgres ép số dư sau = trước + chênh (trigger), một sự kiện ghi một lần mỗi phần.

Phần bị chạm = phần lượt của các lượt trong sự kiện + mọi phần liệu trình của các
khách ấy (ít, rẻ). Phần lượt khác của khách không tính lại: sự kiện không chạm tới
thì số của nó không đổi.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import astuple, fields
from datetime import datetime
from typing import Any

import asyncpg

from clinicai.services.tai_chinh.doc.nghia_vu import SoDu
from clinicai.services.tai_chinh.gia_tri import DongNguon, Nguon
from clinicai.services.tai_chinh.nghia_vu import (
    so_du_cac_goi,
    so_du_cac_luot,
    so_du_cac_vi,
)

#: Loại dòng theo sự kiện gây ra. Không có trong bảng → DOI_CHIEU.
LOAI_THEO_SU_KIEN: Mapping[str, str] = {
    "payment.service_collected": "THU",
    "payment.medicine_collected": "THU",
    "payment.collection_undone": "HUY_PHIEU",
    "payment.refunded": "HOAN",
    "payment.refund_requested": "HOAN",
    "payment.refund_closed": "HOAN",
    "service.completed": "LAM_XONG",
    "consultation.completed": "LAM_XONG",
    "medicine.dispensed": "LAM_XONG",
    "service.not_performed": "BO_DICH_VU",
    "service.completion_undone": "BO_DICH_VU",
    "service.start_cancelled": "BO_DICH_VU",
    "service_order.cancelled": "BO_DICH_VU",
    "consultation.reopened": "BO_DICH_VU",
    "medicine.dispense_undone": "BO_DICH_VU",
    "medicine.returned_by_customer": "TRA_THUOC",
    "medicine.customer_return_undone": "TRA_THUOC",
    "lieu_trinh.revised": "LIEU_TRINH",
    "lieu_trinh.prepay_set": "LIEU_TRINH",
    "lieu_trinh.session_relinked": "LIEU_TRINH",
    "debt.written_off": "XOA_NO",
    "debt.write_off_undone": "KHOI_PHUC_NO",
}


def loai_dong(su_kien_ten: str | None, *, dau_ky: bool, phan: str = "") -> str:
    """Loại dòng. Phần ``vi`` chỉ đổi khi trả bằng ví (thu / huỷ lần thu ``VI``)
    → ``DUNG_VI``; hoàn ví đi phiếu hoàn của lượt giữ tiền (loại HOAN ở phần lượt)."""
    if dau_ky:
        return "DAU_KY"
    loai = LOAI_THEO_SU_KIEN.get(su_kien_ten or "", "DOI_CHIEU")
    return "DUNG_VI" if phan == "vi" and loai in ("THU", "HUY_PHIEU") else loai


def tru(a: SoDu, b: SoDu) -> SoDu:
    return SoDu(*(x - y for x, y in zip(astuple(a), astuple(b), strict=True)))


def can_ghi_phan(
    hien: Mapping[tuple[str, str], SoDu],
    cuoi: Mapping[tuple[str, str], SoDu],
    truoc_moc: Mapping[tuple[str, str], bool],
    su_kien_ten: str | None,
) -> list[tuple[str, str, str, SoDu, SoDu]]:
    """Các dòng phải ghi: (khách, phần, loại, chênh, sau). Khoá = (khách, phần).
    Thuần."""
    khong = SoDu(0, 0, 0, 0)
    out: list[tuple[str, str, str, SoDu, SoDu]] = []
    for k in sorted(hien):
        sau, truoc = hien[k], cuoi.get(k)
        chenh = tru(sau, truoc or khong)
        if chenh == khong:
            continue
        dau_ky = truoc is None and truoc_moc.get(k, False)
        loai = loai_dong(su_kien_ten, dau_ky=dau_ky, phan=k[1])
        out.append((k[0], k[1], loai, chenh, sau))
    return out


_LUOT_SQL = """
SELECT v.visit_id::text AS visit_id, v.clinic_patient_id::text AS khach,
       -- Nạp đầu kỳ xong rồi thì việc mới của lượt cũ là phát sinh (như sổ doanh thu).
       v.created_at < coalesce(m.bat_dau, '-infinity')
           AND (NOT m.nap_xong OR m.nap_hong ? v.visit_id::text) AS truoc_moc
  FROM public.visit v
  LEFT JOIN public.tai_chinh_moc m ON m.clinic_id = v.clinic_id
 WHERE v.clinic_id = $1::uuid AND v.visit_id::text = ANY($2::text[])
"""

_GOI_MOC_SQL = """
SELECT 'lieu_trinh:' || lt.id::text AS phan, lt.clinic_patient_id::text AS khach,
       lt.tao_luc < coalesce(m.bat_dau, '-infinity')
           AND (NOT m.nap_xong OR EXISTS (
               SELECT 1 FROM public.visit v
                WHERE v.clinic_id = lt.clinic_id
                  AND v.clinic_patient_id = lt.clinic_patient_id
                  AND m.nap_hong ? v.visit_id::text)) AS truoc_moc
  FROM public.lieu_trinh lt
  LEFT JOIN public.tai_chinh_moc m ON m.clinic_id = lt.clinic_id
 WHERE lt.clinic_id = $1::uuid AND lt.clinic_patient_id::text = ANY($2::text[])
"""

_CUOI_SQL = """
SELECT DISTINCT ON (clinic_patient_id, phan)
       clinic_patient_id::text AS khach, phan, so_du_vi, so_du_nhan_truoc,
       so_du_cho_hoan, so_du_khach_no, so_du_no_da_xoa,
       loai = 'DAU_KY' AND ghi_luc >= $4::timestamptz AS dau_ky_sau_chup
  FROM public.so_nghia_vu
 WHERE clinic_id = $1::uuid AND clinic_patient_id::text = ANY($2::text[])
   AND phan = ANY($3::text[])
 ORDER BY clinic_patient_id, phan, seq DESC
"""

_GHI_SQL = """
INSERT INTO public.so_nghia_vu (
    clinic_id, clinic_patient_id, phan, visit_id, loai,
    chenh_vi, chenh_nhan_truoc, chenh_cho_hoan, chenh_khach_no, chenh_no_da_xoa,
    so_du_vi, so_du_nhan_truoc, so_du_cho_hoan, so_du_khach_no, so_du_no_da_xoa,
    su_kien_id, su_kien_ten, boi, luc)
VALUES ($1::uuid, $2::uuid, $3, $4::uuid, $5, $6, $7, $8, $9, $10, $11, $12, $13,
        $14, $15, $16::uuid, $17, $18::uuid, $19)
ON CONFLICT (clinic_id, su_kien_id, clinic_patient_id, phan)
    WHERE su_kien_id IS NOT NULL DO NOTHING
"""


def _so_du(r: Mapping[str, Any]) -> SoDu:
    return SoDu(*(int(r[f"so_du_{f.name}"]) for f in fields(SoDu)))


async def doc_so_du(
    conn: asyncpg.Connection,
    clinic_id: str,
    visit_ids: Sequence[str],
    khach: Sequence[str],
    nguon: Mapping[Nguon, tuple[DongNguon, int]] | None = None,
) -> dict[tuple[str, str], SoDu]:
    """Số dư hiện tại của mọi phần bị chạm. Khoá (khách, phần). ``nguon``: giá trị
    các lượt đã đọc sẵn, khỏi đọc lại."""
    khach_cua = {
        str(r["visit_id"]): str(r["khach"])
        for r in await conn.fetch(_LUOT_SQL, clinic_id, list(visit_ids))
    }
    hien: dict[tuple[str, str], SoDu] = {}
    luot = await so_du_cac_luot(conn, clinic_id, sorted(khach_cua), nguon)
    for phan, sd in luot.items():
        hien[(khach_cua[phan.removeprefix("luot:")], phan)] = sd
    for phan, (kh, sd) in (await so_du_cac_goi(conn, clinic_id, khach)).items():
        hien[(kh, phan)] = sd
    for kh, sd in (await so_du_cac_vi(conn, clinic_id, khach)).items():
        hien[(kh, "vi")] = sd
    return hien


async def nghia_vu_phai_ghi(
    conn: asyncpg.Connection,
    clinic_id: str,
    visit_ids: Sequence[str],
    khach: Sequence[str],
    su_kien_ten: str | None = None,
    hien: Mapping[tuple[str, str], SoDu] | None = None,
    chup_luc: datetime | None = None,
) -> list[tuple[str, str, str, SoDu, SoDu]]:
    """Các dòng sổ còn thiếu so với số dư của các lượt và khách. Chỉ đọc; rỗng = sổ
    đúng."""
    luot = {
        str(r["visit_id"]): r
        for r in await conn.fetch(_LUOT_SQL, clinic_id, list(visit_ids))
    }
    if hien is None:
        hien = await doc_so_du(conn, clinic_id, sorted(luot), khach)
    moc = {
        (str(r["khach"]), f"luot:{v}"): bool(r["truoc_moc"]) for v, r in luot.items()
    } | {
        (str(r["khach"]), str(r["phan"])): bool(r["truoc_moc"])
        for r in await conn.fetch(_GOI_MOC_SQL, clinic_id, list(khach))
    }
    rows = await conn.fetch(
        _CUOI_SQL, clinic_id, list(khach), sorted({p for _, p in hien}), chup_luc
    )
    cuoi = {(str(r["khach"]), str(r["phan"])): _so_du(r) for r in rows}
    bo = {(str(r["khach"]), str(r["phan"])) for r in rows if r["dau_ky_sau_chup"]}
    hien = {k: s for k, s in hien.items() if k not in bo}
    return can_ghi_phan(hien, cuoi, moc, su_kien_ten)


async def khoa_so_nghia_vu(
    conn: asyncpg.Connection, clinic_id: str, khach: str
) -> None:
    """Khoá giao dịch của bên GHI SỔ: hai sự kiện cùng khách ghi lần lượt.

    Khác khoá tiêu ví (``nghia_vu.khoa_khach``) có chủ ý: lệnh ở quầy giữ lượt rồi
    mới khoá khách, bên ghi sổ khoá khách rồi mới chạm lượt (khoá ngoại). Dùng
    chung một khoá thì hai bên chờ nhau và Postgres huỷ một bên."""
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtext($1))",
        f"ghi_so_nghia_vu:{clinic_id}:{khach}",
    )


async def ghi_chenh_nghia_vu(
    conn: asyncpg.Connection,
    *,
    clinic_id: str,
    visit_ids: Sequence[str] = (),
    khach_ids: Sequence[str] = (),
    luc: datetime,
    su_kien_id: str | None = None,
    su_kien_ten: str | None = None,
    boi: str | None = None,
    hien: Mapping[tuple[str, str], SoDu] | None = None,
    chup_luc: datetime | None = None,
) -> int:
    """Tính lại các phần bị chạm, ghi phần chênh. Trả số dòng đã thêm.

    ``hien``, ``chup_luc``: như ``so_doanh_thu.ghi_chenh_doanh_thu``."""
    ids = sorted({str(v) for v in visit_ids if v})
    async with conn.transaction():
        luot = await conn.fetch(_LUOT_SQL, clinic_id, ids)
        khach = sorted(
            {str(k) for k in khach_ids if k} | {str(r["khach"]) for r in luot}
        )
        if not khach:
            return 0
        # Khoá theo KHÁCH, thứ tự cố định: hai sự kiện cùng khách tính lần lượt.
        for kh in khach:
            await khoa_so_nghia_vu(conn, clinic_id, kh)
        dong = await nghia_vu_phai_ghi(
            conn, clinic_id, ids, khach, su_kien_ten, hien, chup_luc
        )
        so = 0
        for kh, phan, loai, chenh, sau in dong:
            visit = phan.removeprefix("luot:") if phan.startswith("luot:") else None
            kq = await conn.execute(
                _GHI_SQL,
                clinic_id,
                kh,
                phan,
                visit,
                loai,
                *astuple(chenh),
                *astuple(sau),
                su_kien_id,
                su_kien_ten,
                boi,
                luc,
            )
            so += int(kq.split()[-1])
        return so


__all__ = [
    "LOAI_THEO_SU_KIEN",
    "can_ghi_phan",
    "doc_so_du",
    "ghi_chenh_nghia_vu",
    "khoa_so_nghia_vu",
    "loai_dong",
    "nghia_vu_phai_ghi",
    "tru",
]
