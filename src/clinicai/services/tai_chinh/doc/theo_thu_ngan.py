"""Bảng tiền theo từng thu ngân: tiền mặt / từng tài khoản / tổng, kèm số khách.

Khuôn bảng 2 trong tệp "Thống kê cuối ngày" của phòng khám: mỗi người một dòng, ba
khối Đã thu · Hoàn, huỷ · Thực thu; khám bệnh đếm KHÁCH, nhà thuốc đếm ĐƠN. Cột và
dòng chỉ hiện thứ có tiền trong kỳ — không cố định số tài khoản hay số quầy.

Chỉ gom ``su_viec_tien``, không có luật tiền riêng. Tiền của ai:
- thu, đổi hình thức, đổi tài khoản → người THU phiếu (người khác sửa hình thức hộ
  thì số của người thu đổi theo, không sinh dòng âm ở tên người sửa); trả trộn thì
  tiền mặt của người lập phiếu, chuyển khoản của người xác minh;
- huỷ → người huỷ; hoàn → người chi tiền hoàn.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import asyncpg

from clinicai.services.phan_thu import TEN_HINH_THUC
from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien
from clinicai.services.tai_chinh.doc.tien_bao_cao import KHAC, TEN_LOAI
from clinicai.services.tai_chinh.doc.tong_dong_tien import OTien, gom
from clinicai.services.tai_khoan_nhan_service import CHUA_PHAN_LOAI

KHONG_RO_NGUOI = "Không rõ người thu"
#: Ba khối của bảng → số tiền của khối (hoàn / huỷ là số dương).
KHOI: dict[str, Callable[[OTien], int]] = {
    "thu": lambda o: o.thu + o.doi,
    "ra": lambda o: o.ra,
    "thuc_thu": lambda o: o.thuc_thu,
}

_NGUOI_THU_SQL = """
SELECT payment_cycle_id::text AS id, coalesce(confirmed_by, created_by)::text AS nguoi
  FROM public.payment_cycle
 WHERE clinic_id = $1::uuid AND payment_cycle_id::text = ANY($2::text[])
"""
_TEN_SQL = """
SELECT s.id::text AS id, s.full_name FROM public.staff s
 WHERE s.id::text = ANY($2::text[])
   AND EXISTS (SELECT 1 FROM public.clinic_membership m
                WHERE m.clinic_id = $1::uuid AND m.staff_id = s.id)
"""
#: Vị trí người ấy đứng khi lập các phiếu này (ghi lúc lập, không đọc lại lịch trực).
_VI_TRI_SQL = """
SELECT q.boi::text AS nguoi,
       array_agg(DISTINCT coalesce(v.ten, q.tram)) AS vi_tri
  FROM public.quay_lap_phieu q
  LEFT JOIN public.vi_tri_lam_viec v ON v.clinic_id = q.clinic_id AND v.code = q.tram
 WHERE q.clinic_id = $1::uuid AND q.tram IS NOT NULL
   AND (q.payment_cycle_id::text = ANY($2::text[])
        OR q.refund_id::text = ANY($3::text[]))
 GROUP BY q.boi
"""
_KHACH_SQL = """
SELECT visit_id::text AS visit_id, clinic_patient_id::text AS khach
  FROM public.visit
 WHERE clinic_id = $1::uuid AND visit_id::text = ANY($2::text[])
"""


async def nguoi_thu_cac_phieu(
    conn: asyncpg.Connection, clinic_id: str, ds: Sequence[SuViecTien]
) -> dict[str, str | None]:
    """phiếu → người thu phiếu ấy."""
    phieu = sorted({s.payment_cycle_id for s in ds})
    return {
        r["id"]: r["nguoi"] for r in await conn.fetch(_NGUOI_THU_SQL, clinic_id, phieu)
    }


def nguoi_cua(s: SuViecTien, nguoi_thu: Mapping[str, str | None]) -> str | None:
    """Khoản tiền này tính cho ai. Thuần. Tiền thu mang sẵn tên người cầm tiền: tiền
    mặt của lần trả trộn là của người LẬP phiếu, dù người khác xác minh chuyển khoản."""
    if s.loai in ("HUY", "HOAN"):
        return s.boi
    cua_phieu = nguoi_thu.get(s.payment_cycle_id)
    return (s.boi or cua_phieu) if s.loai == "THU" else cua_phieu


def cot_cua(s: SuViecTien) -> tuple[str, str | None]:
    """(hình thức, tài khoản) — cột của bảng; tài khoản chỉ có ở chuyển khoản."""
    ht = s.hinh_thuc or KHAC
    return ht, (s.tai_khoan_id or "") if ht == "TRANSFER" else None


def _o_thu_ngan(
    ds: Sequence[SuViecTien], dem: Callable[[SuViecTien], str]
) -> dict[str, Any]:
    """Một ô: ba khối, mỗi khối số tiền + số khách (đơn) có tiền ở khối ấy. Một khách
    trả hai hình thức đếm 1 ở mỗi cột và 1 ở cột tổng. Thuần."""
    theo: dict[str, list[SuViecTien]] = defaultdict(list)
    for s in ds:
        theo[dem(s)].append(s)
    rieng = [gom(v) for v in theo.values()]
    tong = gom(ds)
    return {
        k: {"so_tien": tinh(tong), "so_luong": sum(1 for o in rieng if tinh(o))}
        for k, tinh in KHOI.items()
    }


def bang_thu_ngan(
    ds: Sequence[SuViecTien],
    *,
    nguoi_thu: Mapping[str, str | None],
    khach_cua: Mapping[str, str],
    ten_nguoi: Mapping[str, str],
    vi_tri: Mapping[str, Sequence[str]],
    ten_tai_khoan: Mapping[str, str],
) -> list[dict[str, Any]]:
    """Một bảng cho mỗi loại tiền có phát sinh. Thuần."""

    def ten_cot(c: tuple[str, str | None]) -> str:
        if c[1] is None:
            return TEN_HINH_THUC.get(c[0], "Khác (dữ liệu cũ)")
        if c[1]:
            return ten_tai_khoan.get(c[1], "Tài khoản khác")
        return f"Chuyển khoản ({CHUA_PHAN_LOAI.lower()})"

    def khoa_khach(s: SuViecTien) -> str:
        return khach_cua.get(s.visit_id or "") or f"phieu:{s.payment_cycle_id}"

    out: list[dict[str, Any]] = []
    for loai, ten_loai in TEN_LOAI.items():
        cua_loai = [s for s in ds if s.kind == loai]
        if not cua_loai:
            continue
        dem = khoa_khach if loai == "dich_vu" else (lambda s: s.payment_cycle_id)
        cot = sorted(
            {cot_cua(s) for s in cua_loai},
            key=lambda c: (c[0] != "CASH", c[0] == KHAC, c[1] == "", ten_cot(c)),
        )

        def hang(
            v: Sequence[SuViecTien],
            cot: Sequence[tuple[str, str | None]] = cot,
            dem: Callable[[SuViecTien], str] = dem,
        ) -> list[dict[str, Any]]:
            return [
                *(_o_thu_ngan([s for s in v if cot_cua(s) == c], dem) for c in cot),
                _o_thu_ngan(v, dem),
            ]

        theo: dict[str | None, list[SuViecTien]] = defaultdict(list)
        for s in cua_loai:
            theo[nguoi_cua(s, nguoi_thu)].append(s)
        dong = [
            {
                "nguoi_id": n,
                "ten": ten_nguoi.get(n or "", KHONG_RO_NGUOI),
                "vi_tri": sorted(vi_tri.get(n or "", ())),
                "o": hang(v),
            }
            for n, v in theo.items()
        ]
        out.append(
            {
                "loai": loai,
                "ten": ten_loai,
                "don_vi": "khách" if loai == "dich_vu" else "đơn",
                "cot": [
                    *(
                        {"hinh_thuc": c[0], "tai_khoan": c[1], "ten": ten_cot(c)}
                        for c in cot
                    ),
                    {"hinh_thuc": None, "tai_khoan": None, "ten": "Tổng"},
                ],
                "dong": sorted(dong, key=lambda d: (d["nguoi_id"] is None, d["ten"])),
                "tong": hang(cua_loai),
            }
        )
    return out


async def doc_bang_thu_ngan(
    conn: asyncpg.Connection,
    clinic_id: str,
    ds: Sequence[SuViecTien],
    ten_tai_khoan: Mapping[str, str],
) -> list[dict[str, Any]]:
    """Bảng theo thu ngân của các việc tiền ``ds`` (đã đọc trong kỳ)."""
    thu = await nguoi_thu_cac_phieu(conn, clinic_id, ds)
    nguoi = sorted({n for s in ds if (n := nguoi_cua(s, thu))})
    vi_tri = await conn.fetch(
        _VI_TRI_SQL,
        clinic_id,
        list(thu),
        sorted({s.refund_id for s in ds if s.refund_id}),
    )
    luot = sorted({s.visit_id for s in ds if s.visit_id})
    khach = await conn.fetch(_KHACH_SQL, clinic_id, luot)
    ten = await conn.fetch(_TEN_SQL, clinic_id, nguoi)
    return bang_thu_ngan(
        ds,
        nguoi_thu=thu,
        khach_cua={r["visit_id"]: r["khach"] for r in khach if r["khach"]},
        ten_nguoi={r["id"]: r["full_name"] for r in ten},
        vi_tri={r["nguoi"]: r["vi_tri"] for r in vi_tri},
        ten_tai_khoan=ten_tai_khoan,
    )


__all__ = [
    "bang_thu_ngan",
    "cot_cua",
    "doc_bang_thu_ngan",
    "nguoi_cua",
    "nguoi_thu_cac_phieu",
]
