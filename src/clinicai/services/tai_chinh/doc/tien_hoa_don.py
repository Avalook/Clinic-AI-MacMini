"""Tiền của màn Hoá đơn (danh sách) — lấy từ dòng tiền một luật (chặng 1b-D).

Trước đây ``hoa_don_projection._period`` / ``tach_tai_khoan`` tự cộng từ phiếu:
hình thức và tài khoản đọc theo bản MỚI NHẤT của phiếu, nên "Đổi hình thức" hôm
nay làm đổi số tiền mặt / chuyển khoản của ngày thu cũ. Giờ mỗi ô tiền là
``tong_dong_tien`` cộng ``su_viec_tien`` trong kỳ, chỉ của phiếu đang hiện.

Phần KHÔNG phải tiền thật (tổng tiền hàng, giảm giá, chờ hoàn, số phiếu) vẫn đọc
từ phiếu — doanh thu là chặng 2.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from typing import Any

from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien
from clinicai.services.tai_chinh.doc.tong_dong_tien import gom, gom_theo
from clinicai.services.tai_khoan_nhan_service import CHUA_PHAN_LOAI


def _cua_phieu(
    ds: Iterable[SuViecTien], phieu: Collection[str], hinh_thuc: str | None
) -> list[SuViecTien]:
    # Không rõ hình thức (phiếu trước CP2) xếp Tiền mặt — như bộ lọc lâu nay.
    hop = {hinh_thuc, None} if hinh_thuc == "CASH" else {hinh_thuc}
    return [
        s
        for s in ds
        if s.payment_cycle_id in phieu and (hinh_thuc is None or s.hinh_thuc in hop)
    ]


def tien_ky(
    ds: Iterable[SuViecTien], phieu: Collection[str], hinh_thuc: str | None = None
) -> dict[str, int]:
    """Bốn ô tiền thật của kỳ cho các phiếu ``phieu``. Thuần.

    ``da_thu`` = thu − huỷ (+ đổi hình thức khi lọc một hình thức); ``da_hoan`` =
    hoàn đã chi; ``thu_rong`` = ``da_thu`` − ``da_hoan``; ``gia_tri_huy`` = phần
    huỷ chưa hoàn (để biết, đã trừ trong ``da_thu``)."""
    o = gom(_cua_phieu(ds, phieu, hinh_thuc))
    return {
        "da_thu": o.thu + o.doi + o.huy,
        "gia_tri_huy": -o.huy,
        "da_hoan": -o.hoan,
        "thu_rong": o.thuc_thu,
    }


def phieu_co_huy(
    ds: Iterable[SuViecTien], phieu: Collection[str], hinh_thuc: str | None = None
) -> set[str]:
    """Phiếu làm nên ``gia_tri_huy``: gồm cả phiếu huỷ lúc chờ chuyển khoản mà đã
    nhận tiền mặt. Đếm từ chính dòng tiền nên số phiếu luôn khớp số tiền. Thuần."""
    return {
        s.payment_cycle_id
        for s in _cua_phieu(ds, phieu, hinh_thuc)
        if s.loai == "HUY" and s.so_tien
    }


def _ten_tai_khoan(bills: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """id tài khoản → tên hiện, từ phiếu và khoản hoàn đang xem."""
    ten: dict[str, Any] = {}
    for p in bills:
        for m in (p, *(p.get("hoan") or [])):
            if m.get("tai_khoan_id"):
                ten.setdefault(str(m["tai_khoan_id"]), m.get("ten_tai_khoan"))
    return ten


def theo_tai_khoan(
    ds: Iterable[SuViecTien],
    bills: Collection[Mapping[str, Any]],
    hinh_thuc: str | None = None,
) -> list[dict[str, Any]]:
    """Chuyển khoản trong kỳ của các phiếu ``bills`` tách theo tài khoản nhận /
    chuyển trả (thu − huỷ − hoàn). Đang lọc Tiền mặt → rỗng. Thuần."""
    if hinh_thuc == "CASH":
        return []
    ten = _ten_tai_khoan(bills)
    phieu = {str(p["id"]) for p in bills}
    nhom = gom_theo(_cua_phieu(ds, phieu, "TRANSFER"), lambda s: s.tai_khoan_id)
    ra = [
        {
            "id": k,
            "ten": ten.get(k) if k else CHUA_PHAN_LOAI,
            "thu": o.thu + o.doi,
            "huy": -o.huy,
            "hoan": -o.hoan,
            "thuc_thu": o.thuc_thu,
        }
        for k, o in nhom.items()
        if o.thu + o.doi or o.huy or o.hoan
    ]
    ra.sort(key=lambda m: (m["id"] is None, str(m["ten"] or "")))
    return ra
