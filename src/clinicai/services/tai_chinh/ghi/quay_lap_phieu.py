"""Quầy lập phiếu (tài chính 1c, kế hoạch mục 4.2) — bảng ``quay_lap_phieu``.

Ghi LÚC TẠO phiếu thu / phiếu hoàn: cơ sở, ca, trạm, nguồn. Trước đây mọi màn đoán
lại mỗi lần xem (cơ sở của lượt, ca theo giờ ca hiện tại, lịch trực đọc lại) nên
sửa giờ ca / lịch trực làm số cũ đổi. Không có bảng "quầy": quầy = (cơ sở, ca, trạm).

Gọi trong CÙNG giao dịch với câu INSERT phiếu, ngay sau nó.
"""

from __future__ import annotations

from typing import Any

from clinicai.api.identity import StaffIdentity, doc_vi_tri_hien_hanh
from clinicai.core.clock import now_vn
from clinicai.core.ma_vi_tri import ma_mau
from clinicai.core.shifts import CAC_CA
from clinicai.services.cashier_scope_service import STATIONS
from clinicai.services.gio_ca_theo_ngay import ca_cua_gio, settings_ca_ngay

#: Trạm thu tiền: thu dịch vụ + quầy thuốc.
TRAM_THU = frozenset(STATIONS["dich_vu"] | STATIONS["thuoc"])


def chon_quay(
    vi_tri: list[tuple[str, str]], ca_dong_ho: str
) -> tuple[str, str | None, str]:
    """(ca, trạm, nguồn) từ vị trí ĐANG trực (đã lọc theo giờ, ``doc_vi_tri_hien_hanh``)
    và ca theo đồng hồ. Đang trực ở trạm thu → ca của lịch (FULL thì ca đồng hồ);
    không trực trạm thu nào → ca đồng hồ, không trạm."""
    for tram, ca in vi_tri:
        if ma_mau(tram) in TRAM_THU:
            return (ca if ca in CAC_CA else ca_dong_ho), tram, "THEO_LICH_TRUC"
    return ca_dong_ho, None, "THU_NGAN_CHON"


async def ghi_quay_lap_phieu(
    conn: Any,
    identity: StaffIdentity,
    *,
    payment_cycle_id: str | None = None,
    refund_id: str | None = None,
) -> None:
    bay_gio = now_vn()
    settings = await settings_ca_ngay(conn, identity.clinic_id, bay_gio.date())
    vi_tri = await doc_vi_tri_hien_hanh(conn, identity.clinic_id, identity.staff_id)
    ca, tram, nguon = chon_quay(vi_tri, ca_cua_gio(bay_gio, settings))
    await conn.execute(
        "INSERT INTO public.quay_lap_phieu (clinic_id, payment_cycle_id, refund_id,"
        " co_so_id, ca, tram, nguon, boi) VALUES ($1::uuid, $2::uuid, $3::uuid,"
        " $4::uuid, $5, $6, $7, $8::uuid)",
        identity.clinic_id,
        payment_cycle_id,
        refund_id,
        identity.location_id,
        ca,
        tram,
        nguon,
        identity.staff_id,
    )
