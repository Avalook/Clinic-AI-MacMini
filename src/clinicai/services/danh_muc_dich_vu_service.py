"""Danh mục dịch vụ & phòng (Tuyền 01/10/2026).

Nguồn sự thật: file phòng khám gửi 01/10 ("Bảng giá dịch vụ trên Kiot"), đã
đồng bộ vào `service_price` bằng migration 20261002100000. Luật "dịch vụ này là
phí khám không, cần phòng không, phòng nào làm được, đang thiếu phòng không"
nằm ở MỘT hàm Postgres `danh_muc_dich_vu(clinic)` (cùng `phong_lam_duoc` với
xếp phòng). File này chỉ đọc hàm ấy cho:

* màn Bảng giá dịch vụ & phòng (`/cashier/dich-vu`) — `doc`;
* cảnh báo "dịch vụ đang bán chưa có phòng" ở trang chủ quản lý — `dem_chua_co_phong`;
* danh mục chỉ định (`phieu_kham_service.tham_chieu_that`) — hàm thuần
  `nhom_hang_hien`, `ly_do_khoa_chi_dinh`, `thu_tu_nhom_hang`.

Gán / bỏ phòng cho một dịch vụ là đổi cấu hình phòng → `ClinicConfigService.
set_service_rooms` (quyền `config.clinic.manage`).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.permissions.can import can

#: Thứ tự nhóm hàng như file phòng khám (Excel 01/10) — nhóm lạ xếp sau, theo tên.
#: Đây cũng là danh sách ô "Nhóm hàng" khi thêm dịch vụ mới (cùng các nhóm đã
#: có dịch vụ) — nhóm chưa có dịch vụ nào phải nằm đây mới chọn được.
#: "Chẩn đoán hình ảnh": Siêu âm tim mạch (BS Thành, 28/10/2026).
THU_TU_NHOM = (
    "Siêu âm",
    "Chẩn đoán hình ảnh",
    "Xét nghiệm",
    "XN thu hộ",
    "Thủ thuật",
    "Dịch vụ khác",
    "Chụp phim ngoài",
    "Phí khám",
)

#: Câu khoá ô chỉ định khi dịch vụ chưa có nhóm việc (máy chủ chỉ định không
#: xếp được — `SERVICE_NOT_MAPPED`). Hiện đúng việc cần làm, không im lặng.
KHOA_CHUA_NHOM_VIEC = "Chưa gắn nhóm việc — quản lý gán ở Bảng giá dịch vụ & phòng"

#: Một câu đọc danh mục cho màn Bảng giá. Tên cũ + mô tả nối theo id: hàm Postgres
#: giữ kiểu trả về cũ (migration cũ tạo lại nó khi chạy lặp — đổi kiểu là vỡ).
SQL_DANH_MUC = (
    "SELECT d.*, sp.ten_cu, sp.mo_ta FROM public.danh_muc_dich_vu($1::uuid) d"
    " JOIN public.service_price sp ON sp.id = d.id AND sp.clinic_id = $1::uuid"
)


def nhom_hang_hien(nhom: Any) -> str | None:
    """Nhóm hàng để HIỆN — hàm thuần.

    "Siêu âm>>Siêu âm thai" (cách KiotViet viết nhóm 3 cấp) → "Siêu âm ›
    Siêu âm thai". Nhóm cũ là ghi chú nhập liệu ("KiotViet 26/09/2026 · CHƯA
    CÓ GIÁ…", "Tiền khám · GIÁ GIẢ ĐỊNH…") không phải nhóm → None.
    """
    if not isinstance(nhom, str):
        return None
    s = " ".join(nhom.split())
    if not s or "KiotViet" in s or "·" in s:
        return None
    return " › ".join(p.strip() for p in s.split(">>") if p.strip()) or None


def thu_tu_nhom_hang(ten: str) -> tuple[int, str]:
    """Khoá sắp nhóm hàng theo thứ tự file phòng khám — hàm thuần."""
    for i, goc in enumerate(THU_TU_NHOM):
        if ten == goc or ten.startswith(goc + " ›"):
            return (i, ten)
    return (len(THU_TU_NHOM), ten)


def ly_do_khoa_chi_dinh(dong: Mapping[str, Any]) -> str | None:
    """Vì sao ô chỉ định của dịch vụ này bị khoá — None = chỉ định được."""
    if not dong.get("node_code"):
        return KHOA_CHUA_NHOM_VIEC
    return None


def _so(v: Any) -> int | None:
    if v is None:
        return None
    try:
        return int(Decimal(str(v)))
    except Exception:  # noqa: BLE001 — số rác: coi như chưa có giá
        return None


def _json(v: Any) -> list[dict[str, Any]]:
    if v is None:
        return []
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return []
    return [dict(x) for x in v] if isinstance(v, list) else []


def dong_danh_muc(r: Mapping[str, Any]) -> dict[str, Any]:
    """Một dòng của hàm `danh_muc_dich_vu` → dạng màn vẽ — hàm thuần."""
    phong = _json(r.get("phong"))
    return {
        "id": str(r["id"]),
        "service_code": r["service_code"],
        "name": r["name"],
        "ten_cu": r.get("ten_cu"),
        "mo_ta": r.get("mo_ta"),
        "nhom": r.get("nhom"),
        "nhom_hien": nhom_hang_hien(r.get("nhom")),
        "unit_price": _so(r.get("unit_price")),
        "active": bool(r.get("active")),
        "billing_owner": r.get("billing_owner") or "CLINIC",
        "billing_owner_chon_tay": bool(r.get("billing_owner_chon_tay")),
        "node_code": r.get("node_code"),
        "ten_nhom_viec": r.get("ten_nhom_viec"),
        "ma_kiotviet": r.get("ma_kiotviet"),
        "gia_tam": bool(r.get("gia_tam")),
        "la_phi_kham": bool(r.get("la_phi_kham")),
        "can_phong": bool(r.get("can_phong")),
        "gan_rieng": bool(r.get("gan_rieng")),
        "phong": [
            {"id": str(p["id"]), "ten": p.get("ten"), "doi_tac": bool(p.get("doi_tac"))}
            for p in phong
        ],
        "chua_co_phong": bool(r.get("chua_co_phong")),
    }


def dong_vat_tu(r: Mapping[str, Any]) -> dict[str, Any]:
    """Một vật tư (`service_price` nhóm vat_tu) → dạng màn vẽ — hàm thuần.

    Vật tư KHÔNG có phòng, nhóm việc, bên thu: chỉ tên, đơn vị, giá, bật / tắt.
    "Bán được" cần được phép kinh doanh, đang dùng và có giá dương — cùng
    hàm với quầy thu (`vat_tu_service.ly_do_khong_ban`)."""
    from clinicai.services.vat_tu_service import ly_do_khong_ban

    khong_ban = ly_do_khong_ban(
        active=bool(r.get("active")),
        don_gia=r.get("unit_price"),
        kinh_doanh=r.get("kinh_doanh_vat_tu"),
    )
    return {
        "id": str(r["id"]),
        "service_code": r["service_code"],
        "name": r["name"],
        "don_vi": r.get("don_vi"),
        "loai_vat_tu": r.get("loai_vat_tu"),
        "gia_nhap": _so(r.get("gia_nhap_vat_tu")),
        "ma_vach": r.get("ma_vach_vat_tu"),
        "kinh_doanh": bool(r.get("kinh_doanh_vat_tu")),
        "can_duyet_nhap": bool(r.get("can_duyet_nhap_vat_tu")),
        "unit_price": _so(r.get("unit_price")),
        "active": bool(r.get("active")),
        "can_ql_duyet": bool(r.get("can_ql_duyet")),
        "chon_nhanh": bool(r.get("chon_nhanh")),
        "ban_duoc": khong_ban is None,
        "ly_do_khong_ban": khong_ban,
    }


async def doc_vat_tu(conn: asyncpg.Connection, clinic_id: str) -> list[dict[str, Any]]:
    """Vật tư bán thêm ở quầy thu dịch vụ (C13, 01/10/2026): cùng Bảng giá,
    KHÔNG qua `danh_muc_dich_vu` (không phòng, không phí khám)."""
    rows = await conn.fetch(
        """
        SELECT id, service_code, name, unit_price, active, don_vi,
               can_ql_duyet, chon_nhanh, loai_vat_tu, gia_nhap_vat_tu,
               ma_vach_vat_tu, kinh_doanh_vat_tu, can_duyet_nhap_vat_tu
          FROM public.service_price
         WHERE clinic_id = $1::uuid AND "group" = 'vat_tu'
         ORDER BY chon_nhanh DESC, (unit_price IS NULL), name
        """,
        clinic_id,
    )
    return [dong_vat_tu(r) for r in rows]


async def dem_chua_co_phong(conn: asyncpg.Connection, clinic_id: str) -> int:
    """Số dịch vụ ĐANG BÁN (trừ phí khám, việc đối tác làm trọn) chưa phòng nội
    bộ nào làm được — cảnh báo trang chủ quản lý."""
    n = await conn.fetchval(
        "SELECT count(*) FROM public.danh_muc_dich_vu($1::uuid) WHERE chua_co_phong",
        clinic_id,
    )
    return int(n or 0)


class DanhMucDichVuService:
    """Đọc danh mục dịch vụ + phòng cho màn Bảng giá dịch vụ & phòng."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def doc(self, *, identity: StaffIdentity) -> dict[str, Any]:
        cid = identity.clinic_id
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                SQL_DANH_MUC + " ORDER BY coalesce(d.ma_kiotviet, d.service_code)",
                cid,
            )
            vat_tu = await doc_vat_tu(conn, cid)
            phong = await conn.fetch(
                """
                SELECT r.id, coalesce(r.name, r.code) AS ten, r.la_doi_tac,
                       l.name AS co_so
                  FROM public.clinic_room r
                  JOIN public.clinic_location l ON l.id = r.location_id
                 WHERE r.clinic_id = $1::uuid AND r.is_active
                 ORDER BY l.name, r.sort, r.code
                """,
                cid,
            )
            # Gán phòng là đổi CẤU HÌNH phòng (lego "Cài đặt phòng khám") — màn
            # Bảng giá mở cho người giữ bảng giá, nên máy chủ nói có sửa được không.
            sua_phong = await can(conn, identity, "config.clinic.manage")
            # Người chỉ XEM bảng giá (kế toán) / thu ngân tra giá đọc được bảng này
            # nhưng không sửa — màn vẽ chữ thay ô sửa. Lệnh ghi vẫn tự chặn ở router.
            sua_gia = await can(conn, identity, "price.service.manage")
        ds = [dong_danh_muc(r) for r in rows]
        nhom = sorted(
            {d["nhom_hien"] for d in ds if d["nhom_hien"]} | {g for g in THU_TU_NHOM},
            key=thu_tu_nhom_hang,
        )
        return {
            "dich_vu": ds,
            "vat_tu": vat_tu,
            "phong": [
                {
                    "id": str(p["id"]),
                    "ten": p["ten"],
                    "doi_tac": bool(p["la_doi_tac"]),
                    "co_so": p["co_so"],
                }
                for p in phong
            ],
            "nhom_hang": nhom,
            "sua_phong_duoc": bool(sua_phong),
            "sua_gia_duoc": bool(sua_gia),
            "so_chua_co_phong": sum(1 for d in ds if d["chua_co_phong"]),
        }
