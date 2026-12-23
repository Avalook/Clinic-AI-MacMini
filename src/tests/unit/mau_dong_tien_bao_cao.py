"""Dòng tiền mẫu cho test thuần của Báo cáo cuối ngày (1b-E).

Từ 1b-E mọi bảng tiền của báo cáo đọc ``su_viec_tien``. Test thuần chỉ có dòng
``lan_thu`` / ``hoan`` / ``doi_hinh_thuc`` như SQL báo cáo trả — module này dựng lại
dòng tiền của khung bằng HÀM THẬT ``su_viec_cua_lan_thu`` theo đúng cờ G4c:
``chi_huy`` = chỉ phần huỷ ở khung này (thu ở khung trước); ``huy_sau_chot`` = huỷ
ở khung sau (khung này chỉ có tiền thu). Tên người làm dùng thẳng làm ``boi``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime, time, timedelta
from typing import Any

from clinicai.core.clock import CLINIC_TZ
from clinicai.services.bao_cao_cuoi_ngay_service import gom_bao_cao, tach_theo_co_so
from clinicai.services.phan_thu import chuan_hinh_thuc
from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien, su_viec_cua_lan_thu


def _khung(tu: date, den: date) -> tuple[datetime, datetime]:
    return (
        datetime.combine(tu, time.min, CLINIC_TZ),
        datetime.combine(den + timedelta(days=1), time.min, CLINIC_TZ),
    )


def _vn(v: datetime | None) -> datetime | None:
    """Mẫu cũ có giờ không múi — DB luôn trả timestamptz, coi là giờ Việt Nam."""
    return v.replace(tzinfo=CLINIC_TZ) if v and v.tzinfo is None else v


def _lan(
    c: Mapping[str, Any], doi: list[Mapping[str, Any]], a: datetime, b: datetime
) -> dict[str, Any]:
    paid = _vn(c.get("paid_at")) or a + timedelta(hours=9)
    closed = _vn(c.get("closed_at")) or paid
    if c.get("chi_huy"):
        paid = min(paid, a - timedelta(days=1))
        closed = closed if a <= closed < b else a + timedelta(hours=1)
    elif c.get("huy_sau_chot"):
        closed = b + timedelta(days=1)
    goc = dict(c)
    if doi:  # dòng báo cáo mang hình thức HIỆU LỰC; dòng tiền cần hình thức lúc thu
        goc["method"], goc["phan"] = doi[0].get("method_cu"), None
    return {
        **goc,
        "id": c.get("id"),
        "status": c.get("status") or "PAID",
        "amount": c.get("amount") or 0,
        "method": goc.get("method"),
        "phan": goc.get("phan"),
        "visit_id": c.get("visit_id"),
        "kind": c.get("kind") or "dich_vu",
        "tai_khoan_id": c.get("tai_khoan_id"),
        "paid_at": paid,
        "closed_at": closed,
        "nguoi_thu": c.get("nguoi_thu"),
        "nguoi_huy": c.get("nguoi_huy"),
        "da_hoan": c.get("da_hoan") or 0,
        "da_hoan_tm": c.get("da_hoan_tm") or 0,
        "doi": [
            {
                "luc": d.get("luc"),
                "method_moi": d.get("method_moi"),
                "tien_mat": d.get("tien_mat"),
                "chuyen_khoan": d.get("chuyen_khoan"),
                "boi": d.get("nguoi"),
            }
            for d in doi
        ],
    }


def dong_tien_bao_cao_mau(
    tu: date,
    den: date,
    lan_thu: Iterable[Mapping[str, Any]],
    hoan: Iterable[Mapping[str, Any]] = (),
    doi_hinh_thuc: Iterable[Mapping[str, Any]] = (),
) -> list[SuViecTien]:
    a, b = _khung(tu, den)
    doi = list(doi_hinh_thuc)
    ds: list[SuViecTien] = []
    for c in lan_thu:
        cua = [d for d in doi if str(d.get("cycle_id")) == str(c.get("id"))]
        ds += su_viec_cua_lan_thu(_lan(c, cua, a, b), a, b)
    for r in hoan:
        if r.get("status") != "COMPLETED":
            continue
        ht = chuan_hinh_thuc(r.get("method"))
        ds.append(
            SuViecTien(
                "HOAN",
                r.get("completed_at") or r.get("created_at") or a,
                -int(r.get("amount") or 0),
                ht,
                r.get("tai_khoan_id") if ht == "TRANSFER" else None,
                str(r.get("cycle_id")),
                str(r.get("refund_id")),
                r.get("visit_id"),
                str(r.get("kind") or "dich_vu"),
                r.get("nguoi"),
                r.get("co_so"),
            )
        )
    return ds


def _dien(kw: dict[str, Any]) -> dict[str, Any]:
    if "dong_tien" not in kw:
        kw["dong_tien"] = dong_tien_bao_cao_mau(
            kw["tu"],
            kw["den"],
            list(kw.get("lan_thu") or []),
            list(kw.get("hoan") or []),
            list(kw.get("doi_hinh_thuc") or []),
        )
    # Mẫu dùng thẳng tên người làm mã nhân viên.
    ma = {s.nguoi_giu for s in kw["dong_tien"] if s.nguoi_giu}
    kw.setdefault("ten_nguoi", {m: m for m in ma})
    return kw


def gom_bao_cao_mau(**kw: Any) -> dict[str, Any]:
    """``gom_bao_cao`` như máy chủ gọi: bảng tiền đọc dòng tiền của khung."""
    return gom_bao_cao(**_dien(kw))


def tach_theo_co_so_mau(**kw: Any) -> list[dict[str, Any]]:
    kw["lan_thu"], kw["hoan"] = list(kw["lan_thu"]), list(kw["hoan"])
    return tach_theo_co_so(**_dien(kw))
