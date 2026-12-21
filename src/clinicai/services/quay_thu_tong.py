"""Số tiền của màn Lịch sử thu và ô tổng tab Giao dịch ở quầy — lấy từ dòng tiền
một luật (chặng 1b-B, 1b-C).

Trước đây ``quay_thu_service.gom_theo_khach`` tự cộng: phiếu huỷ trừ CẢ phiếu,
khoản hoàn đã chi cũng trừ — phiếu hoàn một phần rồi huỷ bị trừ hai lần (kế hoạch
tài chính mục 3.3), và tiền mặt/chuyển khoản đọc hình thức MỚI NHẤT nên đổi hình
thức hôm nay làm đổi số ngày cũ. Giờ mọi con số tiền ở màn này là
``tai_chinh.doc.tong_dong_tien`` cộng ``su_viec_tien`` trong đúng khung đang xem.

Tổng vẫn = cộng các dòng ĐANG THẤY: chỉ việc tiền của phiếu / khoản hoàn có trên
danh sách (sau lọc tìm, hình thức, người thu) mới vào ô.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import date, datetime
from typing import Any

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import doc_moc_gio
from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien
from clinicai.services.tai_chinh.doc.tong_dong_tien import (
    Khung,
    OTien,
    gom,
    gom_theo,
    khung_ngay,
    su_viec_trong_khung,
)


def _theo_hinh_thuc(o: OTien | None) -> int:
    # Tiền về theo hình thức: thu + đổi (đổi CK→TM chuyển số giữa hai ô, tổng giữ).
    return 0 if o is None else o.thu + o.doi


def _trong_khung(luc: object, khung: Sequence[Khung]) -> bool:
    t = doc_moc_gio(luc)
    return t is not None and any(tu <= t < den for tu, den in khung)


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


def thuc_thu_cua_phieu(
    ds: Iterable[SuViecTien], phieu: Collection[str], kinds: Collection[str]
) -> int:
    """Thực thu của các phiếu ``phieu`` (đúng quầy ``kinds``): thu − huỷ − hoàn
    trong khung ``ds`` đã đọc; đổi hình thức không đổi tổng. Thuần."""
    return gom(
        s for s in ds if s.kind in kinds and s.payment_cycle_id in phieu
    ).thuc_thu


async def thuc_thu_giao_dich(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    tu: date,
    den: date,
    starts: list[datetime] | None,
    ends: list[datetime] | None,
    rows: Iterable[Mapping[str, Any]],
    kinds: Collection[str],
) -> int:
    """Ô tổng tab Giao dịch (chặng 1b-C, Tuyền đồng ý 21/12): trước đây màn tự cộng
    mọi lần thu ``PAID``, không trừ hoàn. Chỉ phiếu đang hiện trên tab mới cộng —
    tab lọc phiếu theo ngày thu, nên hoàn/huỷ hôm nay của phiếu ngày khác nằm ở
    ngày của phiếu đó, không ở đây."""
    # Không lọc cơ sở ở bước đọc dòng tiền: ``rows`` (phiếu đang hiện) đã lọc cơ
    # sở / quầy / người, và chỉ việc tiền của các phiếu ấy được cộng.
    ds = await su_viec_trong_khung(
        conn, clinic_id=identity.clinic_id, khung=khung_ngay(tu, den, starts, ends)
    )
    return thuc_thu_cua_phieu(ds, {str(r["id"]) for r in rows}, kinds)
