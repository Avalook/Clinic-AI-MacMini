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
from clinicai.services.phan_thu import TRA_VI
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


def _dong_thu_trong_khung(
    e: dict[str, Any], thu: Sequence[SuViecTien], khung: Sequence[Khung]
) -> None:
    """Phiếu mà tiền (một phần hay tất cả) thuộc khung khác: chuyển khoản về ca sau,
    ngày sau, hoặc do người khác xác minh. Dòng chỉ ghi phần của khung đang xem, phần
    kia để ở ``phan_ngoai_khung``; không thì cộng dòng ra khác ô tổng. Trả bằng ví
    không phải tiền thật nên giữ nguyên số trên phiếu."""
    trong = sum(s.so_tien for s in thu)
    if e.get("bang_vi") or trong >= e["so_tien"]:
        return
    e["phan_ngoai_khung"] = e["so_tien"] - trong
    e["so_tien"] = trong
    if thu:
        e["luc"] = min(s.luc for s in thu).isoformat()
    elif _trong_khung(e.get("tao_luc"), khung):
        # Không đồng nào thuộc khung: phiếu hiện vì được LẬP trong khung.
        e["luc"] = e["tao_luc"]


def xep_su_kien(g: dict[str, Any]) -> None:
    """Xếp các việc của một khách theo giờ, ghi giờ đầu và giờ cuối. Thuần."""
    g["su_kien"].sort(key=lambda s: s["luc"] or "")
    g["dau"] = g["su_kien"][0]["luc"] if g["su_kien"] else None
    g["cuoi"] = g["su_kien"][-1]["luc"] if g["su_kien"] else None


def _ngoai_khung(
    rows: Iterable[Mapping[str, Any]], ds: Iterable[SuViecTien]
) -> dict[str, int]:
    """Phiếu ĐÃ THU mà một phần tiền thuộc ca, ngày hoặc người thu khác → số ấy.
    Phiếu trả bằng ví không phải tiền thật nên không có ở đây. Thuần."""
    trong: dict[str, int] = {}
    for s in ds:
        if s.loai == "THU":
            co = trong.get(s.payment_cycle_id, 0)
            trong[s.payment_cycle_id] = co + s.so_tien
    ra = {
        str(r["id"]): int(r["amount"] or 0) - trong.get(str(r["id"]), 0)
        for r in rows
        if r["status"] == "PAID" and r["method"] != TRA_VI
    }
    return {k: v for k, v in ra.items() if v > 0}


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
    thu: dict[str, list[SuViecTien]] = {}
    for s in thay:
        if s.loai == "THU":
            thu.setdefault(s.payment_cycle_id, []).append(s)
    for g in khach:
        o = theo_luot.get(g["visit_id"], OTien())
        g["tong_goc"], g["tong_hoan"], g["con_lai"] = o.thu, o.ra, o.thuc_thu
        for e in g["su_kien"]:
            if e["loai"] == "thu":
                _dong_thu_trong_khung(e, thu.get(e["id"], ()), khung)
            if e["loai"] != "huy":
                continue
            if e["id"] in huy:
                e["so_tien"] = huy[e["id"]].huy
            elif _trong_khung(e.get("luc"), khung):
                # Huỷ trong khung mà không có tiền rời két: đã hoàn đủ trước đó.
                e["so_tien"] = 0
        xep_su_kien(g)  # giờ của dòng thu vừa đổi theo khung
    khach.sort(key=lambda g: g["cuoi"] or "", reverse=True)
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


#: Phiếu gốc của các khoản hoàn, chỉ phiếu thu TRƯỚC ngày đang xem ($3).
_PHIEU_TRUOC_SQL = """
SELECT pc.payment_cycle_id::text AS id, pc.paid_at, p.full_name, p.patient_code
  FROM public.payment_cycle pc
  JOIN public.visit v ON v.visit_id = pc.visit_id AND v.clinic_id = pc.clinic_id
  LEFT JOIN public.patient p
    ON p.clinic_patient_id = v.clinic_patient_id AND p.clinic_id = v.clinic_id
 WHERE pc.clinic_id = $1::uuid AND pc.payment_cycle_id = ANY($2::uuid[])
   AND (pc.paid_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date < $3::date
"""


async def _hoan_phieu_truoc(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    tu: date,
    hoan: Collection[SuViecTien],
) -> list[dict[str, Any]]:
    """Từng khoản trong ``hoan`` mà phiếu gốc thu trước ngày ``tu``."""
    if not hoan:
        return []
    ma = sorted({s.payment_cycle_id for s in hoan})
    phieu = {
        r["id"]: r
        for r in await conn.fetch(_PHIEU_TRUOC_SQL, identity.clinic_id, ma, tu)
    }
    return [
        {
            "refund_id": s.refund_id,
            "ten": phieu[s.payment_cycle_id]["full_name"],
            "ma_bn": phieu[s.payment_cycle_id]["patient_code"],
            "so_tien": -s.so_tien,
            "hinh_thuc": s.hinh_thuc,
            "luc": s.luc.isoformat(),
            "thu_luc": phieu[s.payment_cycle_id]["paid_at"].isoformat(),
        }
        for s in hoan
        if s.payment_cycle_id in phieu
    ]


async def tong_giao_dich(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    tu: date,
    den: date,
    starts: list[datetime] | None,
    ends: list[datetime] | None,
    rows: Iterable[Mapping[str, Any]],
    kinds: Collection[str],
    nguoi: str | None,
) -> dict[str, Any]:
    """Ô tổng tab Giao dịch: phiếu đang hiện, TRỪ khoản hoàn chi trong khung cho
    phiếu của ngày trước (Tuyền 22/12 — trước đó tiền rời két hôm nay mà không tab
    nào trừ). ``nguoi``: người chỉ xem sổ của mình → chỉ khoản chính họ chi.

    Trả ``thuc_thu`` (đã trừ), ``hoan_phieu_truoc`` (từng khoản, để giải thích số) và
    ``ngoai_khung``: phiếu → phần tiền không thuộc khung đang xem."""
    rows = list(rows)
    # Không lọc cơ sở ở bước đọc dòng tiền: ``rows`` (phiếu đang hiện) đã lọc cơ
    # sở / quầy / người; khoản hoàn phiếu cũ thì lọc ngay dưới, cùng luật của tab
    # (lượt chưa gắn cơ sở vẫn hiện).
    ds = await su_viec_trong_khung(
        conn, clinic_id=identity.clinic_id, khung=khung_ngay(tu, den, starts, ends)
    )
    ds = [s for s in ds if nguoi is None or s.nguoi_giu in (None, nguoi)]
    hien = {str(r["id"]) for r in rows}
    co_so = identity.location_id or None
    truoc = await _hoan_phieu_truoc(
        conn,
        identity,
        tu,
        [
            s
            for s in ds
            if s.loai == "HOAN"
            and s.kind in kinds
            and s.payment_cycle_id not in hien
            and (co_so is None or s.co_so in (None, co_so))
            and (nguoi is None or s.boi == nguoi)
        ],
    )
    tong_truoc = sum(k["so_tien"] for k in truoc)
    return {
        "thuc_thu": thuc_thu_cua_phieu(ds, hien, kinds) - tong_truoc,
        "hoan_phieu_truoc": truoc,
        "ngoai_khung": _ngoai_khung(rows, ds),
        "tong_hoan_phieu_truoc": tong_truoc,
    }
