"""Hoàn tiền cho phiếu của NGÀY CŨ (Tuyền chốt 22/12/2026: "Chỉ quản lý").

Phiếu cũ = ngày thu (giờ VN) trước hôm nay. Hai việc, hai quyền:

* lập khoản hoàn MỚI trên phiếu cũ: chỉ Quản lý. Phiếu của hôm nay giữ luật
  06/10 — ai có quyền thu loại tiền đó thì hoàn được;
* xác nhận đã chuyển / đóng khoản hoàn ĐÃ LẬP: người có quyền thu loại tiền đó,
  kể cả phiếu cũ — khoản chuyển khoản để qua đêm không được treo.

Tiền hoàn luôn tính vào ngày chi; số của ngày thu không đổi (``doc.dong_tien``).

Luật áp cho lệnh hoàn theo phiếu (``HoanTienService.tao``) và "Hoàn tiền thừa" của
lượt ở quầy, ở check-out, ở màn Nợ và ví (``hoan_tien_thua`` — Tuyền chốt thêm 22/12).
Hoàn ở bàn xét nghiệm đi đường riêng, chưa có chốt nào.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime
from typing import Any

import asyncpg

from clinicai.api.identity import ClinicRole, StaffIdentity
from clinicai.core.clock import CLINIC_TZ, hom_nay_vn
from clinicai.core.exceptions import SafetyGateError

CAU_CHI_QUAN_LY = (
    "Phiếu này thu từ ngày trước — chỉ Quản lý hoàn tiền được. Nhờ Quản lý mở"
    " đúng ngày thu của phiếu rồi bấm Hoàn tiền."
)


def la_phieu_cu(paid_at: datetime | None, hom_nay: date | None = None) -> bool:
    """Ngày thu (giờ VN) trước hôm nay; chưa thu thì không phải phiếu cũ. Thuần."""
    if paid_at is None:
        return False
    return paid_at.astimezone(CLINIC_TZ).date() < (hom_nay or hom_nay_vn())


def _duoc_hoan_moi(identity: StaffIdentity, phieu_cu: bool) -> bool:
    return not phieu_cu or identity.co_vai([ClinicRole.MANAGEMENT])


#: Ở khối "Tiền thừa" Quản lý bấm hoàn ngay tại chỗ, không phải mở lại ngày thu.
CAU_NHO_QUAN_LY = (
    "Phiếu này thu từ ngày trước — chỉ Quản lý hoàn tiền được. Nhờ Quản lý hoàn giúp;"
    " chưa hoàn thì tiền vẫn nằm trong ví khách."
)


def ly_do_khong_hoan(identity: StaffIdentity, phieu_cu: bool) -> str | None:
    """Câu thay cho nút "Hoàn tiền thừa"; ``None`` = người này hoàn được. Thuần."""
    return None if _duoc_hoan_moi(identity, phieu_cu) else CAU_NHO_QUAN_LY


def gan_ly_do_hoan(
    identity: StaffIdentity, tien_thua: dict[str, Any] | None
) -> dict[str, Any] | None:
    """Khối tiền thừa của một lượt + ``ly_do_khong_hoan`` cho màn. Thuần."""
    if tien_thua is None:
        return None
    cu = bool(tien_thua.get("phieu_cu"))
    return {**tien_thua, "ly_do_khong_hoan": ly_do_khong_hoan(identity, cu)}


async def chan_hoan_phieu_cu(
    conn: asyncpg.Connection, identity: StaffIdentity, payment_cycle_id: str
) -> None:
    """403 câu tiếng Việt khi người không phải Quản lý hoàn mới trên phiếu cũ.
    Phiếu không có / chưa thu: để lệnh hoàn tự trả đúng câu của nó."""
    paid_at = await conn.fetchval(
        "SELECT paid_at FROM public.payment_cycle"
        " WHERE payment_cycle_id = $1::uuid AND clinic_id = $2::uuid",
        payment_cycle_id,
        identity.clinic_id,
    )
    if not _duoc_hoan_moi(identity, la_phieu_cu(paid_at)):
        raise SafetyGateError(CAU_CHI_QUAN_LY)


def gan_co_hoan(
    identity: StaffIdentity,
    hoan: dict[str, dict[str, Any]],
    lan_thu: Iterable[Mapping[str, Any]],
    quyen_thu: Mapping[str, bool],
) -> None:
    """Gắn cờ nút cho từng phiếu trong ``hoan`` (sửa tại chỗ) — màn chỉ hiện theo cờ.

    ``quyen_thu``: loại tiền → người xem đang thu được loại ấy không."""
    for r in lan_thu:
        h = hoan.get(r["id"])
        if h is None:
            continue
        cu = la_phieu_cu(r["paid_at"])
        thu_duoc = bool(quyen_thu.get(r["kind"]))
        h["phieu_cu"] = cu
        h["duoc_xu_ly"] = thu_duoc
        h["duoc_hoan_moi"] = thu_duoc and _duoc_hoan_moi(identity, cu)


__all__ = [
    "CAU_CHI_QUAN_LY",
    "chan_hoan_phieu_cu",
    "gan_co_hoan",
    "gan_ly_do_hoan",
    "la_phieu_cu",
    "ly_do_khong_hoan",
]
