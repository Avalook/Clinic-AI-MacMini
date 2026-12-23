"""Truy ngược một con số của Báo cáo cuối ngày xuống danh sách phiếu.

Quyền và phạm vi (ngày, ca, cơ sở) như chính báo cáo (``ReportAccessService``), cùng
khung giờ (``khung_ca``) và cùng nguồn (``su_viec_tien``, ``so_no``) — nên danh sách
luôn cộng ra đúng số đang hiện.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.core.exceptions import SafetyGateError
from clinicai.services.bao_cao_cuoi_ngay_service import doc_khoang, khung_ca
from clinicai.services.co_so_bao_cao import doc_co_so
from clinicai.services.gio_ca_theo_ngay import settings_ca_ngay
from clinicai.services.report_access_service import ReportAccessService
from clinicai.services.so_no_service import KY_SQL, PHAI_THU, gom_so_no_ky
from clinicai.services.tai_chinh.doc.phien_doc import TRAN_DONG, goi_danh_sach
from clinicai.services.tai_chinh.doc.tong_dong_tien import (
    Khung,
    khung_ngay,
    su_viec_trong_khung,
)
from clinicai.services.tai_chinh.doc.truy_nguon_tien import (
    danh_sach_tien,
    khach_cua_cac_luot,
    kiem_o_tien,
)


async def _khung(
    conn: asyncpg.Connection, cid: str, tu: str | None, den: str | None, ca: str | None
) -> Khung:
    a, b = doc_khoang(tu, den)
    if a == b and ca:
        k = khung_ca(a, ca, await settings_ca_ngay(conn, cid, a))
        if k:
            return k[0], k[1]
    return khung_ngay(a, b)[0]


async def _quyen(
    pool: asyncpg.Pool,
    identity: StaffIdentity,
    *,
    tu: str | None,
    den: str | None,
    ca: str | None,
    co_so: str | None,
    day_du: bool = False,
) -> str | None:
    """Cơ sở được xem; không được xem tiền → từ chối (báo cáo cũng giấu số ấy)."""
    access, location = await ReportAccessService(pool).authorize(
        identity, tu=tu, den=den, ca=ca, co_so=co_so
    )
    if not access["tai_chinh"] or (day_du and not access.get("tai_chinh_day_du")):
        raise SafetyGateError("Bạn không được xem phần tiền của báo cáo này.")
    return doc_co_so(location)


async def dong_tien_cuoi_ngay(
    pool: asyncpg.Pool,
    identity: StaffIdentity,
    *,
    tu: str | None,
    den: str | None,
    ca: str | None,
    co_so: str | None,
    o: str,
    loai: str | None,
    hinh_thuc: str | None,
    tai_khoan: str | None,
    nguoi: str | None,
) -> dict[str, Any]:
    kiem_o_tien(o)
    cs = await _quyen(
        pool, identity, tu=tu, den=den, ca=ca, co_so=co_so, day_du=nguoi is not None
    )
    cid = identity.clinic_id
    async with (
        pool.acquire() as conn,
        conn.transaction(isolation="repeatable_read", readonly=True),
    ):
        khung = await _khung(conn, cid, tu, den, ca)
        return await danh_sach_tien(
            conn,
            cid,
            await su_viec_trong_khung(conn, clinic_id=cid, khung=[khung], co_so=cs),
            o=o,
            hinh_thuc=hinh_thuc,
            tai_khoan=tai_khoan,
            loai=loai if loai in ("dich_vu", "thuoc") else None,
            nguoi=nguoi,
        )


def tien_tra_no(dong: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Từng lần khách trả nợ của lượt đã về. Số tiền tách bằng đúng ``gom_so_no_ky``
    của báo cáo (phần giảm giá không phải tiền). Thuần."""
    ra = []
    for d in dong:
        if d["loai"] != "THU":
            continue
        t = gom_so_no_ky([d])[PHAI_THU]["thu"]
        if t["tien_mat"] + t["chuyen_khoan"] > 0:
            ra.append({**dict(d), "tien": t["tien_mat"] + t["chuyen_khoan"], **t})
    return sorted(ra, key=lambda r: r["luc"], reverse=True)


async def no_thu_duoc_cuoi_ngay(
    pool: asyncpg.Pool,
    identity: StaffIdentity,
    *,
    tu: str | None,
    den: str | None,
    ca: str | None,
    co_so: str | None,
) -> dict[str, Any]:
    cs = await _quyen(pool, identity, tu=tu, den=den, ca=ca, co_so=co_so, day_du=True)
    cid = identity.clinic_id
    async with (
        pool.acquire() as conn,
        conn.transaction(isolation="repeatable_read", readonly=True),
    ):
        a, b = await _khung(conn, cid, tu, den, ca)
        ds = tien_tra_no(await conn.fetch(KY_SQL, cid, a, b, cs))
        hien = ds[:TRAN_DONG]
        khach = await khach_cua_cac_luot(conn, cid, (r["visit_id"] for r in hien))
    return goi_danh_sach(
        "bao_cao_cuoi_ngay.no_thu_duoc",
        [
            {
                "khach_id": None,
                "ten_khach": None,
                "ma_khach": None,
                **khach.get(r["visit_id"], {}),
                "luc": r["luc"],
                "loai": "THU",
                "nhan": "Khách trả nợ",
                "so_tien": r["tien"],
                "hinh_thuc": _hinh_thuc(r),
                "tai_khoan": None,
                "phieu_id": r["phieu_id"] or "",
                "visit_id": r["visit_id"],
            }
            for r in hien
        ],
        so_dong=len(ds),
        tong=sum(r["tien"] for r in ds),
    )


def _hinh_thuc(r: Mapping[str, Any]) -> str:
    if r["tien_mat"] and r["chuyen_khoan"]:
        return "Tiền mặt + chuyển khoản"
    return "Tiền mặt" if r["tien_mat"] else "Chuyển khoản"


async def dem_no_ky(
    conn: asyncpg.Connection,
    clinic_id: str,
    *,
    tu_luc: datetime,
    den_luc: datetime,
    co_so: str | None = None,
) -> dict[str, int]:
    """Số lượt có nợ phát sinh và số lần khách trả nợ trong kỳ (hiện cạnh số tiền)."""
    dong = await conn.fetch(KY_SQL, clinic_id, tu_luc, den_luc, co_so)
    return {
        "no": len(
            {
                r["visit_id"]
                for r in dong
                if r["chieu"] == PHAI_THU and r["so_tien"] > 0 and r["loai"] != "DAU_KY"
            }
        ),
        "no_thu_duoc": len(tien_tra_no(dong)),
    }


__all__ = ["dem_no_ky", "dong_tien_cuoi_ngay", "no_thu_duoc_cuoi_ngay", "tien_tra_no"]
