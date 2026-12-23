"""Quản lý xử lý nợ và ví: xoá / khôi phục nợ, số ngày nhắc, hoàn ví (4.6, M14).

Mỗi lệnh ghi một SỰ VIỆC (bảng `xoa_no`, `nhac_no_cai_dat`) rồi phát sự kiện; số dư
nợ sau xoá do sổ nghĩa vụ tính (`nghia_vu.ap_xoa_no`). Doanh thu không đổi. Quyền
cắt ở đây (`accounting.debt.manage`), màn chỉ nhận cờ.
"""

from __future__ import annotations

import json
from typing import Any

import asyncpg

from clinicai.api.exceptions import ConflictError, NotFoundError, ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.events.catalogue_tai_chinh import XoaNo
from clinicai.events.emit import emit_event, nguoi
from clinicai.permissions.can import doi_quyen
from clinicai.services.hoan_tac_service import doc_ly_do
from clinicai.services.lenh_kham_core import ma_uuid
from clinicai.services.tai_chinh.ghi.hoan_vi_mot_phan import doc_so_tien_hoan
from clinicai.services.tai_chinh.gia_tri import gia_tri_cac_luot
from clinicai.services.tai_chinh.nghia_vu import so_du_cac_luot, so_du_nguon

QUYEN_XU_LY = "accounting.debt.manage"
SO_NGAY_MAC_DINH = 30
LY_DO_TOI_THIEU = 5


def doc_so_ngay_nhac_no(x: object) -> int | None:
    """Số ngày nhắc nợ 1–365 (số nguyên hoặc chuỗi số); rác → None (không ném)."""
    if isinstance(x, bool):
        return None
    if isinstance(x, str) and x.strip().isdigit():
        x = int(x.strip())
    return x if isinstance(x, int) and 1 <= x <= 365 else None


def _can_ly_do(ly_do: object) -> str:
    s = doc_ly_do(ly_do)
    if s is None or len(s) < LY_DO_TOI_THIEU:
        raise ValidationError(f"Ghi lý do (ít nhất {LY_DO_TOI_THIEU} ký tự).")
    return s


#: Khoá lượt như lúc thu / huỷ phiếu: hai việc không chen nhau trên cùng khoản nợ.
_LUOT_SQL = """
SELECT clinic_patient_id::text AS khach FROM public.visit
 WHERE clinic_id = $1::uuid AND visit_id = $2::uuid
   FOR UPDATE
"""

_GHI_XOA_SQL = """
INSERT INTO public.xoa_no
       (clinic_id, clinic_patient_id, visit_id, so_tien, ly_do, boi, dong)
VALUES ($1::uuid, $2::uuid, $3::uuid, $4, $5, $6::uuid, $7::jsonb)
RETURNING id::text
"""


async def _no_tung_dong(conn: asyncpg.Connection, cid: str, visit_id: str) -> str:
    """Nợ của từng nguồn trong lượt lúc xoá (JSON) — quầy trừ đúng các dòng này."""
    nguon = await gia_tri_cac_luot(conn, cid, [visit_id])
    return json.dumps(
        [
            {"nguon_loai": loai, "nguon_id": ma, "so_tien": no}
            for (loai, ma), (d, gia) in nguon.items()
            if (no := so_du_nguon(d, gia).khach_no) > 0
        ]
    )


async def xoa_no(
    pool: asyncpg.Pool, identity: StaffIdentity, *, visit_id: object, ly_do: object
) -> dict[str, Any]:
    """Xoá toàn bộ nợ hiện có của một lượt. Lượt hết nợ / đã xoá → 409."""
    vid = ma_uuid(visit_id, "Mã lượt không hợp lệ.")
    s = _can_ly_do(ly_do)
    cid = identity.clinic_id
    async with pool.acquire() as conn, conn.transaction():
        await doi_quyen(conn, identity, QUYEN_XU_LY)
        khach = await conn.fetchval(_LUOT_SQL, cid, vid)
        if khach is None:
            raise NotFoundError("Không tìm thấy lượt khám.")
        no = (await so_du_cac_luot(conn, cid, [vid]))[f"luot:{vid}"].khach_no
        if no <= 0:
            raise ConflictError("Lượt này không còn nợ (hoặc nợ đã được xoá).")
        dong = await _no_tung_dong(conn, cid, vid)
        try:
            xid = await conn.fetchval(
                _GHI_XOA_SQL, cid, khach, vid, no, s, identity.staff_id, dong
            )
        except asyncpg.UniqueViolationError:
            raise ConflictError("Nợ của lượt này vừa được xoá.") from None
        p = XoaNo(xoa_no_id=xid, visit_id=vid, clinic_patient_id=khach, so_tien=no)
        await emit_event(
            conn,
            ten="debt.written_off",
            clinic_id=cid,
            aggregate_id=xid,
            payload=p,
            boi=nguoi(identity),
            correlation_id=vid,
        )
    return {"xoa_no_id": xid, "so_tien": no}


_DONG_XOA_SQL = """
UPDATE public.xoa_no
   SET khoi_phuc_luc = now(), khoi_phuc_boi = $3::uuid, ly_do_khoi_phuc = $4
 WHERE clinic_id = $1::uuid AND id = $2::uuid AND khoi_phuc_luc IS NULL
RETURNING visit_id::text, clinic_patient_id::text AS khach, so_tien
"""


async def khoi_phuc_no(
    pool: asyncpg.Pool, identity: StaffIdentity, *, xoa_no_id: object, ly_do: object
) -> dict[str, Any]:
    """Lệnh bù của xoá nợ: nợ quay lại đúng như trước khi xoá."""
    xid = ma_uuid(xoa_no_id, "Mã lần xoá nợ không hợp lệ.")
    s = _can_ly_do(ly_do)
    cid = identity.clinic_id
    async with pool.acquire() as conn, conn.transaction():
        await doi_quyen(conn, identity, QUYEN_XU_LY)
        r = await conn.fetchrow(_DONG_XOA_SQL, cid, xid, identity.staff_id, s)
        if r is None:
            co = await conn.fetchval(
                "SELECT EXISTS (SELECT 1 FROM public.xoa_no"
                " WHERE clinic_id = $1::uuid AND id = $2::uuid)",
                cid,
                xid,
            )
            if co:
                raise ConflictError("Lần xoá nợ này đã được khôi phục.")
            raise NotFoundError("Không tìm thấy lần xoá nợ này.")
        p = XoaNo(
            xoa_no_id=xid,
            visit_id=str(r["visit_id"]),
            clinic_patient_id=str(r["khach"]),
            so_tien=int(r["so_tien"]),
        )
        await emit_event(
            conn,
            ten="debt.write_off_undone",
            clinic_id=cid,
            aggregate_id=xid,
            payload=p,
            boi=nguoi(identity),
            correlation_id=p.visit_id,
        )
    return {"xoa_no_id": xid, "so_tien": p.so_tien}


async def so_ngay_nhac(conn: asyncpg.Connection, clinic_id: str) -> int:
    v = await conn.fetchval(
        "SELECT so_ngay FROM public.nhac_no_cai_dat WHERE clinic_id = $1::uuid"
        " ORDER BY seq DESC LIMIT 1",
        clinic_id,
    )
    return int(v) if v is not None else SO_NGAY_MAC_DINH


async def dat_so_ngay_nhac(
    pool: asyncpg.Pool, identity: StaffIdentity, *, so_ngay: object
) -> dict[str, Any]:
    """Đặt số ngày nhắc nợ. Mỗi lần một dòng mới (giữ ai đổi, lúc nào, số cũ)."""
    n = doc_so_ngay_nhac_no(so_ngay)
    if n is None:
        raise ValidationError("Số ngày nhắc nợ là số nguyên từ 1 đến 365.")
    async with pool.acquire() as conn, conn.transaction():
        await doi_quyen(conn, identity, QUYEN_XU_LY)
        cu = await so_ngay_nhac(conn, identity.clinic_id)
        if cu != n:
            await conn.execute(
                "INSERT INTO public.nhac_no_cai_dat (clinic_id, so_ngay, boi)"
                " VALUES ($1::uuid, $2, $3::uuid)",
                identity.clinic_id,
                n,
                identity.staff_id,
            )
    return {"so_ngay": n, "so_ngay_cu": cu}


async def hoan_vi(
    pool: asyncpg.Pool,
    identity: StaffIdentity,
    *,
    visit_id: object,
    ly_do: object,
    method: str | None = None,
    so_tien: object = None,
    da_thay: int | None = None,
) -> dict[str, Any]:
    """Hoàn tiền ví của MỘT lượt cho khách (M14); ``so_tien`` bỏ trống = hoàn hết
    phần của lượt, ``da_thay`` = tiền thừa của lượt màn đang hiện (khác lúc này →
    409). Không có đường riêng: chính là
    phiếu hoàn tiền thừa của lượt (``hoan_tien_thua``) — két, dòng tiền, quầy, sổ
    nghĩa vụ đi đúng đường cũ; ví âm thì ``phat_hoan`` chặn (409). ``method`` bỏ
    trống = theo hình thức lần thu gốc."""
    # Import muộn: hoan_tien_service → su_kien_hoan → vi → … tạo vòng import.
    from clinicai.services.hoan_tien_service import HoanTienService

    vid = ma_uuid(visit_id, "Mã lượt không hợp lệ.")
    s = _can_ly_do(ly_do)
    # Số khách lấy lại (None = hết phần của lượt).
    n = doc_so_tien_hoan(so_tien)
    async with pool.acquire() as conn:
        await doi_quyen(conn, identity, QUYEN_XU_LY)
    kq = await HoanTienService(pool).hoan_tien_thua(
        identity=identity,
        visit_id=vid,
        reason=s,
        method=method,
        so_tien=n,
        da_thay=da_thay,
    )
    if kq.get("already"):
        raise ConflictError(
            "Lượt này không còn tiền để hoàn ở đây. Tiền khám hoặc tiền thuốc trả dư"
            " thì hoàn ở Thu ngân, trên phiếu thu của lượt."
        )
    return {"so_tien": int(kq["amount"]), "refund_ids": list(kq["refund_ids"])}


__all__ = [
    "QUYEN_XU_LY",
    "SO_NGAY_MAC_DINH",
    "dat_so_ngay_nhac",
    "doc_so_ngay_nhac_no",
    "hoan_vi",
    "khoi_phuc_no",
    "so_ngay_nhac",
    "xoa_no",
]
