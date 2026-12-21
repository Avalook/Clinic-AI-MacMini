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
from datetime import datetime
from typing import Any

import asyncpg

from clinicai.services.tai_chinh.doc.nghia_vu import SoDu
from clinicai.services.tai_chinh.nghia_vu import so_du_cac_goi, so_du_cac_luot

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
    "wallet.used": "DUNG_VI",
    "wallet.refund_requested": "HOAN_VI",
}


def loai_dong(su_kien_ten: str | None, *, dau_ky: bool) -> str:
    if dau_ky:
        return "DAU_KY"
    return LOAI_THEO_SU_KIEN.get(su_kien_ten or "", "DOI_CHIEU")


def tru(a: SoDu, b: SoDu) -> SoDu:
    return SoDu(
        a.vi - b.vi,
        a.nhan_truoc - b.nhan_truoc,
        a.cho_hoan - b.cho_hoan,
        a.khach_no - b.khach_no,
    )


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
        out.append((k[0], k[1], loai_dong(su_kien_ten, dau_ky=dau_ky), chenh, sau))
    return out


_LUOT_SQL = """
SELECT v.visit_id::text AS visit_id, v.clinic_patient_id::text AS khach,
       v.created_at < coalesce(m.bat_dau, '-infinity') AS truoc_moc
  FROM public.visit v
  LEFT JOIN public.tai_chinh_moc m ON m.clinic_id = v.clinic_id
 WHERE v.clinic_id = $1::uuid AND v.visit_id::text = ANY($2::text[])
"""

_GOI_MOC_SQL = """
SELECT 'lieu_trinh:' || lt.id::text AS phan,
       lt.tao_luc < coalesce(m.bat_dau, '-infinity') AS truoc_moc
  FROM public.lieu_trinh lt
  LEFT JOIN public.tai_chinh_moc m ON m.clinic_id = lt.clinic_id
 WHERE lt.clinic_id = $1::uuid AND lt.clinic_patient_id::text = ANY($2::text[])
"""

_CUOI_SQL = """
SELECT DISTINCT ON (clinic_patient_id, phan)
       clinic_patient_id::text AS khach, phan, so_du_vi, so_du_nhan_truoc,
       so_du_cho_hoan, so_du_khach_no
  FROM public.so_nghia_vu
 WHERE clinic_id = $1::uuid AND clinic_patient_id::text = ANY($2::text[])
   AND phan = ANY($3::text[])
 ORDER BY clinic_patient_id, phan, seq DESC
"""

_GHI_SQL = """
INSERT INTO public.so_nghia_vu (
    clinic_id, clinic_patient_id, phan, visit_id, loai,
    chenh_vi, chenh_nhan_truoc, chenh_cho_hoan, chenh_khach_no,
    so_du_vi, so_du_nhan_truoc, so_du_cho_hoan, so_du_khach_no,
    su_kien_id, su_kien_ten, boi, luc)
VALUES ($1::uuid, $2::uuid, $3, $4::uuid, $5, $6, $7, $8, $9, $10, $11, $12, $13,
        $14::uuid, $15, $16::uuid, $17)
ON CONFLICT (clinic_id, su_kien_id, clinic_patient_id, phan)
    WHERE su_kien_id IS NOT NULL DO NOTHING
"""


def _so_du(r: Mapping[str, Any]) -> SoDu:
    return SoDu(
        int(r["so_du_vi"]),
        int(r["so_du_nhan_truoc"]),
        int(r["so_du_cho_hoan"]),
        int(r["so_du_khach_no"]),
    )


async def _hien_tai(
    conn: asyncpg.Connection,
    clinic_id: str,
    luot: Mapping[str, Mapping[str, Any]],
    khach: Sequence[str],
) -> tuple[dict[tuple[str, str], SoDu], dict[tuple[str, str], bool]]:
    """Số dư hiện tại + cờ trước mốc của mọi phần bị chạm. Khoá (khách, phần)."""
    hien: dict[tuple[str, str], SoDu] = {}
    moc: dict[tuple[str, str], bool] = {}
    for phan, sd in (await so_du_cac_luot(conn, clinic_id, sorted(luot))).items():
        r = luot[phan.removeprefix("luot:")]
        hien[(str(r["khach"]), phan)] = sd
        moc[(str(r["khach"]), phan)] = bool(r["truoc_moc"])
    goi_moc = {
        str(r["phan"]): bool(r["truoc_moc"])
        for r in await conn.fetch(_GOI_MOC_SQL, clinic_id, list(khach))
    }
    for phan, (kh, sd) in (await so_du_cac_goi(conn, clinic_id, khach)).items():
        hien[(kh, phan)] = sd
        moc[(kh, phan)] = goi_moc.get(phan, False)
    return hien, moc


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
    them: Mapping[tuple[str, str], SoDu] | None = None,
) -> int:
    """Tính lại các phần bị chạm, ghi phần chênh. Trả số dòng đã thêm.

    ``them``: số dư hiện tại của phần không tính từ nguồn tiền (ví chung, xoá nợ —
    3b/3c) do nơi gọi đưa vào, khoá (khách, phần)."""
    ids = sorted({str(v) for v in visit_ids if v})
    async with conn.transaction():
        luot = {
            str(r["visit_id"]): r for r in await conn.fetch(_LUOT_SQL, clinic_id, ids)
        }
        khach = sorted(
            {str(k) for k in khach_ids if k}
            | {str(r["khach"]) for r in luot.values()}
            | {k for k, _ in (them or {})}
        )
        if not khach:
            return 0
        # Khoá theo KHÁCH, thứ tự cố định: hai sự kiện cùng khách tính lần lượt.
        for kh in khach:
            await conn.execute(
                "SELECT pg_advisory_xact_lock(hashtext($1))",
                f"so_nghia_vu_khach:{clinic_id}:{kh}",
            )
        hien, moc = await _hien_tai(conn, clinic_id, luot, khach)
        hien.update(them or {})
        rows = await conn.fetch(
            _CUOI_SQL, clinic_id, khach, sorted({p for _, p in hien})
        )
        cuoi = {(str(r["khach"]), str(r["phan"])): _so_du(r) for r in rows}
        so = 0
        for kh, phan, loai, chenh, sau in can_ghi_phan(hien, cuoi, moc, su_kien_ten):
            visit = phan.removeprefix("luot:") if phan.startswith("luot:") else None
            kq = await conn.execute(
                _GHI_SQL,
                clinic_id,
                kh,
                phan,
                visit,
                loai,
                *(chenh.vi, chenh.nhan_truoc, chenh.cho_hoan, chenh.khach_no),
                *(sau.vi, sau.nhan_truoc, sau.cho_hoan, sau.khach_no),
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
    "ghi_chenh_nghia_vu",
    "loai_dong",
    "tru",
]
