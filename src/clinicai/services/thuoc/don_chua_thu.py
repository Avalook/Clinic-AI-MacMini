"""Bản in ĐƠN THUỐC CHƯA THU TIỀN của một lượt (Tuyền 03/12/2026,
`docs/KE-HOACH-DON-THUOC-LIEU-NGAY.md` việc 3).

Nút "In" cạnh "Tạo bill" ở khối thu tiền thuốc: khách cầm đơn đi khi chưa trả
(đổi ý, mua nơi khác, xin đơn để hỏi người nhà). Bản in ghi to "CHƯA THU TIỀN" —
theo mẫu phiếu hướng dẫn "CHƯA THANH TOÁN" của quầy dịch vụ.

Không tính tiền lần thứ hai: dòng + giá + tổng là ĐÚNG hoá đơn quầy thu đang thấy
(`bill_service.tinh_hoa_don(kind="thuoc")`). Dòng khoá vì hết hàng in kèm lý do,
không giá. Lượt đã thu / đang chờ xác minh → 409: in hoá đơn thuốc đã thu thay.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import asyncpg

from clinicai.api.exceptions import ConflictError, NotFoundError
from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import CLINIC_TZ
from clinicai.services.bill_service import DongHoaDon, tinh_hoa_don
from clinicai.services.pharmacy_service import PharmacyService
from clinicai.services.quay_thu_service import _DAU_PHIEU_SQL, _KHACH_SQL

DA_THU = (
    "Tiền thuốc của lượt này đã thu (hoặc đang chờ xác minh) — in hoá đơn thuốc "
    "đã thu thay cho đơn chưa thu."
)


def dong_in(d: DongHoaDon) -> dict[str, Any]:
    """Một dòng bản in (bảng A4: tên · đơn giá · số lượng · thành tiền — không in
    cách dùng / lưu ý, Tuyền 09/12/2026). Thuần. Dòng khoá: giá / thành tiền None."""
    khoa = d.ly_do_khoa is not None
    gia = None if khoa or d.don_gia is None else int(d.don_gia)
    thanh_tien = None if khoa or d.thanh_tien is None else int(d.thanh_tien)
    return {
        "ten": d.ten,
        "so_luong": float(d.so_luong),
        "don_vi": d.don_vi,
        "don_gia": gia,
        "thanh_tien": thanh_tien,
        "ly_do_khoa": d.ly_do_khoa,
    }


async def don_chua_thu(
    pool: asyncpg.Pool, identity: StaffIdentity, visit_id: str
) -> dict[str, Any]:
    """Dữ liệu bản in đơn thuốc CHƯA THU của lượt `visit_id`."""
    cid = identity.clinic_id
    async with pool.acquire() as conn:
        dau = await conn.fetchrow(_DAU_PHIEU_SQL, cid, visit_id)
        if dau is None:
            raise NotFoundError("Không tìm thấy lượt khám này.")
        if await PharmacyService._da_thu_tien_thuoc(conn, identity, visit_id):
            raise ConflictError(DA_THU)
        k = await conn.fetchrow(_KHACH_SQL, cid, [visit_id])
        hd = await tinh_hoa_don(conn, clinic_id=cid, visit_id=visit_id, kind="thuoc")
    dong = sorted([*hd.dong, *hd.dong_khoa], key=lambda d: d.ly_do_khoa is not None)
    return {
        "visit_id": visit_id,
        "luc": datetime.now(CLINIC_TZ).isoformat(),
        "phong_kham": dau["phong_kham"],
        "co_so": dau["co_so"],
        "dia_chi": dau["dia_chi"],
        "khach": k["ten"] if k else None,
        "ma_bn": k["ma_bn"] if k else None,
        "so_booking": k["so_booking"] if k else None,
        "so_tiep_don": k["so_tiep_don"] if k else None,
        "bac_si": k["bac_si"] if k else None,
        "dong": [dong_in(d) for d in dong],
        "tong": hd.tong,
        "chua_thu": True,
    }


__all__ = ["DA_THU", "dong_in", "don_chua_thu"]
