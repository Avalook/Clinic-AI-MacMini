"""Ô tiền của Báo cáo cuối ngày / cuối ca — từ dòng tiền một luật (chặng 1b-E).

Trước đây ``bao_cao_cuoi_ngay_service.gom_bao_cao`` tự cộng thu / huỷ / hoàn từ
dòng ``payment_cycle`` với hình thức HIỆU LỰC (bản mới nhất): đổi hình thức hôm sau
làm số tiền mặt / chuyển khoản của ngày thu nhảy theo. Giờ mọi bảng tiền của báo
cáo (tổng, theo hình thức, tài khoản, loại, người, ngày) là ``gom_theo`` trên
``su_viec_tien`` của khung đang xem. Danh sách (phiếu huỷ, giảm giá, top dịch vụ)
vẫn đọc dòng phiếu — đó là chứng từ, không phải tiền.

Khuôn ô giữ như cũ để màn / Excel / ảnh chụp chốt ca không đổi: ``thu`` (gồm đổi
hình thức vào − ra), ``huy`` và ``hoan`` là số DƯƠNG, ``thuc_thu`` = thu − huỷ − hoàn.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from datetime import date, timedelta
from typing import Any

from clinicai.services.phan_thu import HINH_THUC_THU, TEN_HINH_THUC
from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien
from clinicai.services.tai_chinh.doc.tong_dong_tien import (
    OTien,
    gom,
    gom_theo,
    ngay_cua_viec_tien,
)
from clinicai.services.tai_khoan_nhan_service import CHUA_PHAN_LOAI

TEN_LOAI = {"dich_vu": "Dịch vụ", "thuoc": "Thuốc / vật tư"}
KHAC = "KHAC"


def o_bao_cao(o: OTien) -> dict[str, int]:
    """Một ô tiền theo khuôn báo cáo (số dương, đổi hình thức nằm trong ``thu``)."""
    return {
        "thu": o.thu + o.doi,
        "huy": -o.huy,
        "hoan": -o.hoan,
        "thuc_thu": o.thuc_thu,
    }


def _so_phieu(ds: Iterable[SuViecTien], loai: str) -> int:
    return len({s.payment_cycle_id for s in ds if s.loai == loai})


def _o_tien_theo(
    ds: Sequence[SuViecTien], khoa: Callable[[SuViecTien], Hashable]
) -> dict[Any, dict[str, int]]:
    """Ô tiền + số phiếu thu theo ``khoa``."""
    nhom = gom_theo(ds, khoa)
    phieu = {k: _so_phieu((s for s in ds if khoa(s) == k), "THU") for k in nhom}
    return {k: {**o_bao_cao(o), "so_phieu": phieu[k]} for k, o in nhom.items()}


def _theo_ngay(ds: Sequence[SuViecTien], tu: date, den: date) -> list[dict[str, Any]]:
    """Một dòng mỗi ngày (kể cả ngày 0) — chỉ khi xem nhiều ngày."""
    if tu == den:
        return []
    o = _o_tien_theo(ds, ngay_cua_viec_tien)
    rong = {**o_bao_cao(OTien()), "so_phieu": 0}
    return [
        {
            "ngay": (tu + timedelta(days=i)).isoformat(),
            **o.get(tu + timedelta(days=i), rong),
        }
        for i in range((den - tu).days + 1)
    ]


def tien_bao_cao(
    ds: Sequence[SuViecTien],
    *,
    tu: date,
    den: date,
    ten_tai_khoan: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Mọi bảng TIỀN của báo cáo trong khung ``ds`` đã lọc (ngày, ca, cơ sở, loại).

    Mỗi việc tiền vào đúng ngày nó xảy ra với hình thức lúc đó — đổi hình thức hôm
    sau không làm đổi số của ngày thu. Bảng theo người thu ở ``gom_bao_cao`` (nó
    chia theo phiếu, không theo dòng tiền). Thuần."""
    tk_ten = ten_tai_khoan or {}
    ht = _o_tien_theo(ds, lambda s: s.hinh_thuc or KHAC)
    tk = _o_tien_theo(
        [s for s in ds if s.hinh_thuc == "TRANSFER"], lambda s: s.tai_khoan_id
    )
    loai = _o_tien_theo(ds, lambda s: s.kind)
    rong = {**o_bao_cao(OTien()), "so_phieu": 0}

    def bo_dem(o: Mapping[str, int]) -> dict[str, int]:
        return {k: v for k, v in o.items() if k != "so_phieu"}

    return {
        "tong": {
            **o_bao_cao(gom(ds)),
            "so_phieu_thu": _so_phieu(ds, "THU"),
            "so_phieu_huy": _so_phieu(ds, "HUY"),
            "so_phieu_hoan": sum(1 for s in ds if s.loai == "HOAN"),
        },
        "theo_hinh_thuc": [
            {
                "ma": m,
                "ten": TEN_HINH_THUC.get(m, "Khác (dữ liệu cũ)"),
                **bo_dem(ht.get(m, rong)),
            }
            for m in (*HINH_THUC_THU, KHAC)
            if m != KHAC or m in ht
        ],
        "theo_tai_khoan": [
            {
                "id": k,
                "ten": tk_ten.get(k, "Tài khoản khác") if k else CHUA_PHAN_LOAI,
                **bo_dem(o),
            }
            for k, o in sorted(
                tk.items(), key=lambda kv: (kv[0] is None, tk_ten.get(kv[0] or "", ""))
            )
        ],
        "theo_loai": [
            {"ma": k, "ten": ten, **bo_dem(loai.get(k, rong))}
            for k, ten in TEN_LOAI.items()
        ],
        "theo_ngay": _theo_ngay(ds, tu, den),
    }


def huy_cua_phieu(ds: Iterable[SuViecTien]) -> dict[str, int]:
    """payment_cycle_id → tiền huỷ (số dương, phần chưa hoàn) trong khung."""
    return {
        k: -o.huy
        for k, o in gom_theo(
            (s for s in ds if s.loai == "HUY"), lambda s: s.payment_cycle_id
        ).items()
    }
