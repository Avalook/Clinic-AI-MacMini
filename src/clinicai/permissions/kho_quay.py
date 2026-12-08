"""Ai sửa được KHO, ai sửa được QUẦY thuốc (Tuyền chốt 08/12/2026).

* KHO (thuốc trong kho, nhập, danh mục & giá, kiểm đếm kho, sửa số ở báo cáo kho): chỉ
  Thủ kho — quyền `pharmacy.kho.manage` (khối `thu_kho`, mặc định Quản lý).
* QUẦY (thuốc tại quầy, chuyển kho ↔ quầy, kiểm kê, khách trả thuốc): Thủ kho mọi lúc,
  hoặc người xếp lịch đứng PHÒNG có khối `truc_quay_thuoc` — chỉ trong giờ ca của mình,
  từ 30 phút trước tới 60 phút sau ca ("phân ca nào thì sửa được ca đó").
* Lần kiểm kê đã CHỐT: chỉ người đang trực ĐÚNG ngày + ca của lần ấy (hoặc Thủ kho).
  Lần còn NHÁP: người đang trực bất kỳ ca nào làm tiếp được — một cơ sở chỉ có một lần
  nháp, khoá nháp của ca trước là khoá cả quầy ca sau.

Bán / giao thuốc ở `/pharmacy` KHÔNG đi qua đây (vẫn `pharmacy.dispense`).

Vì sao không dùng `v_quyen_thuc_te` cho quầy: view ấy cấp quyền theo lịch CẢ NGÀY;
luật này theo CA. Giờ ca đọc `clinic.settings.ca_lam_viec` qua `core.shifts` — cùng
nguồn với đặt lịch và kiểm kê ca, không bản thứ hai. Không phụ thuộc công tắc
`luat_ca_dang_bat` (công tắc ấy đổi quyền của MỌI vai, việc này chỉ của quầy thuốc).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import CLINIC_TZ, now_vn
from clinicai.core.exceptions import SafetyGateError
from clinicai.core.shifts import CAC_CA, Window, ca_tu_settings, covers, shift_windows
from clinicai.permissions.can import can

QUYEN_THU_KHO = "pharmacy.kho.manage"
KHOI_TRUC_QUAY = "truc_quay_thuoc"
PHUT_TRUOC_CA = 30
PHUT_SAU_CA = 60

CAU_KHO = (
    "Chỉ Thủ kho sửa được kho thuốc. Nếu bạn là thủ kho, nhờ quản lý bật quyền"
    " “Thủ kho” cho bạn ở màn Phân quyền."
)
CAU_QUAY = (
    "Lúc này bạn không trong ca trực quầy thuốc. Người được xếp lịch ở quầy thuốc sửa"
    " được từ 30 phút trước tới 60 phút sau giờ ca của mình; ngoài giờ nhờ Thủ kho."
)

NgayCa = tuple[date, str]


def ca_dang_truc(
    dong: Iterable[tuple[date, str]],
    hom_nay: date,
    phut: int,
    bang_ca: Mapping[str, Window],
) -> frozenset[NgayCa]:
    """Thuần: các (ngày, ca) đang trực lúc ``phut`` của ``hom_nay``.

    ``dong`` = (ngày lịch, mã ca) của người này ở phòng quầy thuốc, hôm nay và hôm
    qua — ca tối kéo quá nửa đêm (ca TỐI 17:30–23:59 + 60 phút) vẫn thuộc ngày hôm
    qua. FULL = cả ba ca của ngày ấy. Mã ca lạ: `shift_windows` coi như cả ngày.
    """
    ket: set[NgayCa] = set()
    for ngay, ma_ca in dong:
        lech = (hom_nay - ngay).days
        if lech not in (0, 1):
            continue
        moc = phut + 24 * 60 * lech
        for ca in CAC_CA if ma_ca == "FULL" else [ma_ca]:
            khoang = [
                (lo - PHUT_TRUOC_CA, hi + PHUT_SAU_CA)
                for lo, hi in shift_windows(ca, 0, 24 * 60, bang_ca)
            ]
            if covers(khoang, moc):
                ket.add((ngay, ca))
    return frozenset(ket)


_LICH_QUAY = """
SELECT w.work_date, w.shift
  FROM public.work_roster w
  JOIN public.vi_tri_lam_viec v
    ON v.clinic_id = w.clinic_id AND v.code = w.station AND v.is_active
  JOIN public.clinic_room r
    ON r.id = v.room_id AND r.clinic_id = w.clinic_id AND r.is_active
  JOIN public.phong_chuc_nang f
    ON f.room_id = r.id AND f.clinic_id = w.clinic_id AND f.work_pack = $5
 WHERE w.clinic_id = $1::uuid
   AND w.staff_id = $2::uuid
   AND w.work_date IN ($3::date, $3::date - 1)
   AND w.status <> 'REJECTED'
   -- Quầy của ĐÚNG cơ sở đang làm (phòng không gắn cơ sở thì tính cho mọi cơ sở).
   AND ($4::uuid IS NULL OR r.location_id IS NULL OR r.location_id = $4::uuid)
"""


async def ca_truc_quay(
    conn: asyncpg.Connection, identity: StaffIdentity, *, luc: datetime | None = None
) -> frozenset[NgayCa]:
    """(Ngày, ca) người này đang trực quầy thuốc lúc ``luc`` (mặc định: bây giờ)."""
    bay_gio = (luc or now_vn()).astimezone(CLINIC_TZ)
    hom_nay = bay_gio.date()
    dong = await conn.fetch(
        _LICH_QUAY,
        identity.clinic_id,
        identity.staff_id,
        hom_nay,
        identity.location_id or None,
        KHOI_TRUC_QUAY,
    )
    if not dong:
        return frozenset()
    settings = await conn.fetchval(
        "SELECT settings FROM public.clinic WHERE id = $1::uuid", identity.clinic_id
    )
    return ca_dang_truc(
        ((r["work_date"], str(r["shift"])) for r in dong),
        hom_nay,
        bay_gio.hour * 60 + bay_gio.minute,
        ca_tu_settings(settings),
    )


@dataclass(frozen=True)
class QuyenKhoQuay:
    """Cờ đã tính sẵn cho màn Kho thuốc — màn chỉ ẩn / hiện nút, không tự suy luật."""

    sua_kho: bool
    sua_quay: bool
    #: (ngày, ca) đang trực — màn so với ngày / ca của từng lần kiểm kê đã chốt.
    ca_truc: tuple[NgayCa, ...]


async def quyen_kho_quay(
    conn: asyncpg.Connection, identity: StaffIdentity
) -> QuyenKhoQuay:
    kho = await can(conn, identity, QUYEN_THU_KHO)
    ca = await ca_truc_quay(conn, identity)
    return QuyenKhoQuay(
        sua_kho=kho, sua_quay=kho or bool(ca), ca_truc=tuple(sorted(ca))
    )


async def doi_sua_kho(conn: asyncpg.Connection, identity: StaffIdentity) -> None:
    if not await can(conn, identity, QUYEN_THU_KHO):
        raise SafetyGateError(CAU_KHO)


async def doi_sua_quay(conn: asyncpg.Connection, identity: StaffIdentity) -> None:
    """Chặn nếu không phải Thủ kho và không đang trực quầy."""
    if await can(conn, identity, QUYEN_THU_KHO):
        return
    if not await ca_truc_quay(conn, identity):
        raise SafetyGateError(CAU_QUAY)


def sua_lan_duoc(q: QuyenKhoQuay, trang_thai: str, ngay_ca: NgayCa) -> bool:
    """Thuần — MỘT chỗ trả lời "sửa được lần kiểm kê này không" cho cả cửa ghi
    (`doi_sua_lan_kiem_ke`) lẫn cờ `sua_duoc` của danh sách lần trên màn."""
    if q.sua_kho:
        return True
    if trang_thai != "CHOT":
        return q.sua_quay
    return ngay_ca in q.ca_truc


_TEN_CA = {"SANG": "Sáng", "CHIEU": "Chiều", "TOI": "Tối"}

_NOI_CHUA_LO = """
SELECT b.noi_chua FROM public.drug_batch b
 WHERE b.clinic_id = $1::uuid
   AND (b.id = $2::uuid
        OR b.id = (SELECT t.drug_batch_id FROM public.inventory_txn t
                    WHERE t.id = $3::uuid AND t.clinic_id = $1::uuid))
"""


async def doi_sua_lo(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    *,
    lo_id: str | None = None,
    txn_id: str | None = None,
) -> None:
    """Lô ở KHO → luật kho; lô ở QUẦY → luật quầy. Không thấy lô → luật kho (chặt
    hơn), để id rác không thành đường vòng; lệnh sau đó tự báo không tìm thấy."""
    noi = await conn.fetchval(
        _NOI_CHUA_LO,
        identity.clinic_id,
        _chuoi_uuid_hoac_none(lo_id),
        _chuoi_uuid_hoac_none(txn_id),
    )
    if noi == "QUAY":
        await doi_sua_quay(conn, identity)
    else:
        await doi_sua_kho(conn, identity)


async def doi_sua_lan_kiem_ke(
    conn: asyncpg.Connection, identity: StaffIdentity, phieu_id: str
) -> None:
    lan = await conn.fetchrow(
        "SELECT ngay, ca, trang_thai FROM public.kiem_ke_ca"
        " WHERE id = $1::uuid AND clinic_id = $2::uuid",
        _chuoi_uuid_hoac_none(phieu_id),
        identity.clinic_id,
    )
    if lan is None:  # không thấy lần: luật quầy; lệnh sau đó tự báo không tìm thấy
        await doi_sua_quay(conn, identity)
        return
    q = await quyen_kho_quay(conn, identity)
    ngay, ma_ca = lan["ngay"], str(lan["ca"])
    if sua_lan_duoc(q, str(lan["trang_thai"]), (ngay, ma_ca)):
        return
    if not q.sua_quay:
        raise SafetyGateError(CAU_QUAY)
    raise SafetyGateError(
        f"Lần kiểm kê này thuộc ca {_TEN_CA.get(ma_ca, ma_ca)} ngày {ngay:%d/%m}"
        " — chỉ người trực đúng ca ấy (trong giờ ca) hoặc Thủ kho sửa được."
    )


def _chuoi_uuid_hoac_none(v: object) -> str | None:
    """Chuỗi UUID hợp lệ hoặc None — id rác không được thành lỗi 500 ở `::uuid`."""
    try:
        return str(uuid.UUID(str(v))) if v else None
    except ValueError:
        return None


__all__ = [
    "CAU_KHO",
    "CAU_QUAY",
    "KHOI_TRUC_QUAY",
    "PHUT_SAU_CA",
    "PHUT_TRUOC_CA",
    "QUYEN_THU_KHO",
    "QuyenKhoQuay",
    "ca_dang_truc",
    "ca_truc_quay",
    "doi_sua_kho",
    "doi_sua_lan_kiem_ke",
    "doi_sua_lo",
    "doi_sua_quay",
    "quyen_kho_quay",
    "sua_lan_duoc",
]
