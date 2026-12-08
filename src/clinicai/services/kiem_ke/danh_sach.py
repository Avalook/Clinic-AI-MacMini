"""Danh sách phiếu kiểm kê của màn, xếp thành LẦN (08/12/2026).

Màn chỉ hiển thị: máy chủ tính sẵn phiếu thuộc lần nào (`goc_id`), lần thứ mấy trong
ngày, nhãn "Đầu ngày" / "★ Cuối ngày" (`la_dau_ngay` / `la_cuoi_ngay` — Tuyền 08/12:
thường một lần/ngày; ≥ 2 lần thì lần 1 là đầu, chốt sau cùng là cuối), lần nào
"★ Dùng lại số" được (`dung_lai_duoc`), cách thêm bản sửa (`cach_sua`), hoàn tác được
không (`co_the_hoan_tac`), người đang xem sửa được lần ấy không (`sua_duoc`, luật ở
`permissions/kho_quay.py`).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import hom_nay_vn
from clinicai.permissions.kho_quay import quyen_kho_quay, sua_lan_duoc
from clinicai.services import kiem_ke_ca_service as kk
from clinicai.services.kiem_ke.lan import cach_sua
from clinicai.services.kiem_ke_ca_service import bi_kiem_sau_chan

CUOI_NGAY = "★ Cuối ngày"
DAU_NGAY = "Đầu ngày"
DANG_DEM = "Đang đếm"


def xep_lan(
    rows: list[dict[str, Any]], hom_nay: date | None = None
) -> list[dict[str, Any]]:
    """Hàm thuần. Một LẦN = phiếu gốc KIEM_KE đã chốt; thứ tự trong ngày theo giờ chốt
    của gốc (bản sửa không đổi thứ tự). Lần đang đếm mang số kế tiếp, nhãn "Đang đếm"
    (Tuyền 08/12: không chữ "nháp"). Phiếu cũ DAU / CUOI / DOT_XUAT: đã chốt thì giữ,
    không số lần; còn dở thì BỎ khỏi danh sách — đường mở tiếp đã đóng (G6 gộp).
    `goc_id` gom bản sửa vào đúng lần của nó. Lần chốt muộn nhất của ngày là ★ cuối
    ngày; lần khác của `hom_nay` dùng lại số được (ngày cũ chỉ xem)."""
    rows = [r for r in rows if r["loai"] == "KIEM_KE" or r["trang_thai"] == "CHOT"]
    theo_id = {r["id"]: r for r in rows}
    for r in rows:
        g = r
        for _ in range(len(rows)):  # chuỗi bản sửa luôn hữu hạn; vòng chặn dữ liệu hỏng
            if g["phieu_truoc_id"] not in theo_id:
                break
            g = theo_id[g["phieu_truoc_id"]]
        r["goc_id"] = g["phieu_truoc_id"] or g["id"]
    theo_ngay: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        if (
            r["loai"] == "KIEM_KE"
            and r["phieu_truoc_id"] is None
            and r["trang_thai"] == "CHOT"
        ):
            theo_ngay[r["ngay"]].append(r)
    so: dict[str, tuple[int, str | None]] = {}
    for lan in theo_ngay.values():
        lan.sort(key=lambda r: r["chot_luc"])
        for i, r in enumerate(lan, 1):
            # Tuyền 08/12: thường một lần/ngày (= cuối ngày); bấm "Kiểm kê cuối ngày"
            # thì ngày có ≥ 2 lần → lần 1 là đầu ngày, lần chốt sau cùng là cuối ngày.
            nhan = CUOI_NGAY if i == len(lan) else DAU_NGAY if i == 1 else None
            so[r["id"]] = (i, nhan)
    for r in rows:
        if r["goc_id"] not in so and r["loai"] == "KIEM_KE" and r["goc_id"] == r["id"]:
            so[r["id"]] = (len(theo_ngay.get(r["ngay"], [])) + 1, DANG_DEM)
        r["lan_thu"], r["nhan_lan"] = so.get(r["goc_id"], (None, None))
        r["la_cuoi_ngay"] = r["nhan_lan"] == CUOI_NGAY
        r["la_dau_ngay"] = r["nhan_lan"] == DAU_NGAY
        r["dung_lai_duoc"] = (
            r["lan_thu"] is not None
            and r["trang_thai"] == "CHOT"
            and r["id"] == r["goc_id"]
            and not r["la_cuoi_ngay"]
            and hom_nay is not None
            and r["ngay"] == hom_nay
        )
    return rows


async def danh_sach_lan(
    pool: asyncpg.Pool, *, identity: StaffIdentity, ngay: Any = None
) -> list[dict[str, Any]]:
    ds = await kk.danh_sach(pool, identity=identity, ngay=ngay)
    rows = xep_lan(ds, hom_nay_vn())
    async with pool.acquire() as conn:
        quyen = await quyen_kho_quay(conn, identity)
        for r in rows:
            # Cùng hàm cửa ghi dùng (`doi_sua_lan_kiem_ke`): màn chỉ ẩn / hiện nút.
            r["sua_duoc"] = sua_lan_duoc(quyen, r["trang_thai"], (r["ngay"], r["ca"]))
            cuoi = r["trang_thai"] == "CHOT" and r["phieu_sau_id"] is None
            r["cach_sua"] = await cach_sua(conn, identity, r) if cuoi else None
            # Cùng điều kiện `hoan_tac_dieu_chinh` kiểm trước khi ghi (trừ ca quản lý
            # đã sửa số sau cùng — máy chủ vẫn trả 409 kèm câu nói rõ).
            r["co_the_hoan_tac"] = (
                r["dieu_chinh_luc"] is not None
                and r["hoan_tac_luc"] is None
                and not await bi_kiem_sau_chan(conn, identity, r["id"])
            )
    return rows
