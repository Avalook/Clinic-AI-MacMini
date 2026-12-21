"""Số tiền của màn Lịch sử thu ở quầy — lấy từ dòng tiền một luật (chặng 1b-B).

Trước đây ``quay_thu_service.gom_theo_khach`` tự cộng: phiếu huỷ trừ CẢ phiếu,
khoản hoàn đã chi cũng trừ — phiếu hoàn một phần rồi huỷ bị trừ hai lần (kế hoạch
tài chính mục 3.3), và tiền mặt/chuyển khoản đọc hình thức MỚI NHẤT nên đổi hình
thức hôm nay làm đổi số ngày cũ. Giờ mọi con số tiền ở màn này là
``tai_chinh.doc.tong_dong_tien`` cộng ``su_viec_tien`` trong đúng khung đang xem.

Tổng vẫn = cộng các dòng ĐANG THẤY: chỉ việc tiền của phiếu / khoản hoàn có trên
danh sách (sau lọc tìm, hình thức, người thu) mới vào ô.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any

from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien
from clinicai.services.tai_chinh.doc.tong_dong_tien import (
    Khung,
    OTien,
    gom,
    gom_theo,
)


def _theo_hinh_thuc(o: OTien | None) -> int:
    # Tiền về theo hình thức: thu + đổi (đổi CK→TM chuyển số giữa hai ô, tổng giữ).
    return 0 if o is None else o.thu + o.doi


def _trong_khung(luc: object, khung: Sequence[Khung]) -> bool:
    if not isinstance(luc, str) or not luc:
        return False
    try:
        t = datetime.fromisoformat(luc)
    except ValueError:
        return False
    return any(tu <= t < den for tu, den in khung)


def ap_tien_lich_su(
    khach: list[dict[str, Any]],
    ds: Iterable[SuViecTien],
    kind: str,
    khung: Sequence[Khung] = (),
) -> dict[str, int]:
    """Điền ``tong_goc`` / ``tong_hoan`` / ``con_lai`` từng dòng khách, số trên dòng
    huỷ, và trả 4 ô tổng (Tổng thu · Tiền mặt · Chuyển khoản · Hoàn/huỷ). Thuần.

    ``khach``: nhóm khách đã lọc (``gom_theo_khach`` → ``loc_khach``), sửa tại chỗ.
    ``ds``: ``su_viec_tien`` trong ``khung`` đang xem. Dòng huỷ ngoài khung vẫn
    hiện (lịch sử) với số cả phiếu nhưng không vào ô — tiền ra ngày khác; huỷ
    trong khung hiện đúng phần chưa hoàn (0 khi đã hoàn đủ). Hoàn lập trong khung
    mà chi xong sau khung: dòng hiện, chưa vào ô.
    """
    phieu = {p["id"] for g in khach for p in g["phieu"]}
    hoan = {e["id"] for g in khach for e in g["su_kien"] if e["loai"] == "hoan"}
    thay = [
        s
        for s in ds
        if s.kind == kind and (s.payment_cycle_id in phieu or s.refund_id in hoan)
    ]
    theo_luot = gom_theo(thay, lambda s: s.visit_id)
    huy = gom_theo((s for s in thay if s.loai == "HUY"), lambda s: s.payment_cycle_id)
    for g in khach:
        o = theo_luot.get(g["visit_id"], OTien())
        g["tong_goc"], g["tong_hoan"], g["con_lai"] = o.thu, o.ra, o.thuc_thu
        for e in g["su_kien"]:
            if e["loai"] != "huy":
                continue
            if e["id"] in huy:
                e["so_tien"] = huy[e["id"]].huy
            elif _trong_khung(e.get("luc"), khung):
                # Huỷ trong khung mà không có tiền rời két: đã hoàn đủ trước đó.
                e["so_tien"] = 0
    tong = gom(thay)
    ht = gom_theo(thay, lambda s: s.hinh_thuc)
    return {
        "tong_thu": tong.thu,
        "tien_mat": _theo_hinh_thuc(ht.get("CASH")),
        "chuyen_khoan": _theo_hinh_thuc(ht.get("TRANSFER")),
        "hoan": tong.ra,
    }
