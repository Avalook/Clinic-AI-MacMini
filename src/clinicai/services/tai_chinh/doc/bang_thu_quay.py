"""Bảng tiền ở quầy: thu ngân tự đối chiếu ca của mình trước khi kiểm tiền.

Cùng bảng với Báo cáo tài chính (``theo_thu_ngan``), chỉ khác phạm vi: người thường
chỉ thấy tiền của CHÍNH MÌNH trong ngày, ca, quầy được phân công; quản lý, kế toán,
trưởng ca thấy mọi thu ngân. Phạm vi do ``pham_vi_doc_so_thu`` quyết, như tab Lịch sử.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import now_vn
from clinicai.core.shifts import CAC_CA
from clinicai.services.cashier_board_service import doc_khoang_ngay
from clinicai.services.cashier_scope_service import CashierScope
from clinicai.services.gio_ca_theo_ngay import ca_cua_gio, settings_ca_ngay
from clinicai.services.so_thu_doc import pham_vi_doc_so_thu
from clinicai.services.tai_chinh.doc.dong_tien import SuViecTien
from clinicai.services.tai_chinh.doc.theo_thu_ngan import (
    doc_bang_thu_ngan,
    nguoi_cua,
    nguoi_thu_cac_phieu,
)
from clinicai.services.tai_chinh.doc.tong_dong_tien import (
    khung_ngay,
    ngay_cua_viec_tien,
    su_viec_trong_khung,
)
from clinicai.services.tai_chinh.doc.truy_nguon_tien import danh_sach_tien, kiem_o_tien
from clinicai.services.tai_chinh.ghi.tien_le_dau_ca import doc_tien_le
from clinicai.services.tai_khoan_nhan_service import ten_cac_tai_khoan


def _quay(kind: object) -> str:
    return "thuoc" if kind == "thuoc" else "dich_vu"


async def _viec_tien(
    conn: asyncpg.Connection, scope: CashierScope, *, quay: str, tu: date, den: date
) -> list[SuViecTien]:
    """Việc tiền của quầy trong phạm vi được xem. Phiếu không rõ cơ sở vẫn hiện, như
    tab Lịch sử — để người đối chiếu không thiếu tiền mà không biết."""
    cid = scope.identity.clinic_id
    co_so = scope.identity.location_id or None
    ds = [
        s
        for s in await su_viec_trong_khung(
            conn, clinic_id=cid, khung=khung_ngay(tu, den, scope.starts, scope.ends)
        )
        if s.kind == quay and (co_so is None or s.co_so in (None, co_so))
    ]
    if scope.actor_id is None:
        return ds
    thu = await nguoi_thu_cac_phieu(conn, cid, ds)
    return [s for s in ds if nguoi_cua(s, thu) == scope.actor_id]


def ngan_keo(
    tien_le: Sequence[Mapping[str, Any]],
    ds: Sequence[SuViecTien],
    nguoi_thu: Mapping[str, str | None],
    ca_theo_ngay: Mapping[date, Any],
) -> list[dict[str, Any]]:
    """Mỗi khoản tiền lẻ kèm tiền mặt PHẢI CÓ trong ngăn kéo của người ấy, ca ấy =
    tiền lẻ + thu tiền mặt − hoàn, huỷ tiền mặt. Thuần."""

    def tien_mat(k: Mapping[str, Any]) -> int:
        return sum(
            s.so_tien
            for s in ds
            if s.hinh_thuc == "CASH"
            and nguoi_cua(s, nguoi_thu) == k["nguoi_id"]
            and ngay_cua_viec_tien(s) == k["ngay"]
            and ca_cua_gio(s.luc, ca_theo_ngay.get(k["ngay"])) == k["ca"]
        )

    return [
        {**k, "thuc_thu_tien_mat": (tm := tien_mat(k)), "phai_co": k["so_tien"] + tm}
        for k in tien_le
    ]


def _duoc_ghi_tien_le(scope: CashierScope, tu: date, den: date) -> bool:
    """Thu ngân đang trong ca trực của mình, đang xem hôm nay."""
    luc = now_vn()
    return (
        scope.actor_id is not None
        and tu == den == luc.date()
        and any(
            a <= luc < b
            for a, b in zip(scope.starts or (), scope.ends or (), strict=True)
        )
    )


async def bang_thu_quay(
    pool: asyncpg.Pool,
    identity: StaffIdentity,
    *,
    tu: str | None,
    den: str | None,
    kind: str,
    ca: str | None,
    co_so: str | None,
) -> dict[str, Any]:
    scope = await pham_vi_doc_so_thu(
        pool, identity, tu=tu, den=den, kind=kind, ca=ca, co_so=co_so
    )
    a, b = doc_khoang_ngay(tu, den)
    quay, cid = _quay(kind), identity.clinic_id
    async with (
        pool.acquire() as conn,
        conn.transaction(isolation="repeatable_read", readonly=True),
    ):
        ds = await _viec_tien(conn, scope, quay=quay, tu=a, den=b)
        ten_tk = await ten_cac_tai_khoan(conn, cid)
        bang = await doc_bang_thu_ngan(conn, cid, ds, ten_tk)
        le = await doc_tien_le(
            conn,
            cid,
            quay=quay,
            tu=a,
            den=b,
            nguoi=scope.actor_id,
            co_so=scope.identity.location_id or None,
        )
        # Người thường mở đúng một ca → chỉ khoản của ca ấy (quản lý xem mọi ca).
        # "FULL" là cả ngày: khoản nào của ngày cũng thuộc nó.
        if scope.starts is not None and ca in CAC_CA:
            le = [k for k in le if k["ca"] == ca]
        thu = await nguoi_thu_cac_phieu(conn, cid, ds) if le else {}
        gio = {n: await settings_ca_ngay(conn, cid, n) for n in {k["ngay"] for k in le}}
    return {
        "bang": bang,
        "chi_cua_minh": scope.actor_id is not None,
        "tien_le": ngan_keo(le, ds, thu, gio),
        "ghi_tien_le_duoc": _duoc_ghi_tien_le(scope, a, b),
    }


async def dong_cua_bang_thu_quay(
    pool: asyncpg.Pool,
    identity: StaffIdentity,
    *,
    tu: str | None,
    den: str | None,
    kind: str,
    ca: str | None,
    co_so: str | None,
    o: str,
    hinh_thuc: str | None,
    tai_khoan: str | None,
    nguoi: str | None,
) -> dict[str, Any]:
    """Các khoản cộng ra một ô của ``bang_thu_quay`` — cùng phạm vi với bảng."""
    kiem_o_tien(o)
    scope = await pham_vi_doc_so_thu(
        pool, identity, tu=tu, den=den, kind=kind, ca=ca, co_so=co_so
    )
    a, b = doc_khoang_ngay(tu, den)
    async with (
        pool.acquire() as conn,
        conn.transaction(isolation="repeatable_read", readonly=True),
    ):
        return await danh_sach_tien(
            conn,
            identity.clinic_id,
            await _viec_tien(conn, scope, quay=_quay(kind), tu=a, den=b),
            o=o,
            hinh_thuc=hinh_thuc,
            tai_khoan=tai_khoan,
            nguoi=nguoi,
        )


__all__ = ["bang_thu_quay", "dong_cua_bang_thu_quay", "ngan_keo"]
