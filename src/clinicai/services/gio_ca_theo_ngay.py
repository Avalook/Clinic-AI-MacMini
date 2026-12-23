"""Giờ ca theo ngày (tài chính 1c, kế hoạch mục 4.2) — bảng ``gio_ca_hieu_luc``.

Một câu hỏi: "ngày D, ca nào từ mấy giờ tới mấy giờ?". Trước đây mọi màn đọc
``clinic.settings`` hiện tại, nên sửa giờ ca hôm nay làm báo cáo / chốt / kiểm kê ca
của ngày cũ cắt lại theo giờ mới. Màn xem MỘT NGÀY CŨ gọi ``settings_ca_ngay``; màn
chỉ xét "bây giờ" (đặt lịch, điều hướng, ca đang trực) vẫn đọc ``clinic.settings`` —
hai bên trùng nhau cho hôm nay vì lần sửa ghi cả hai.

Trả về dạng ``clinic.settings`` (``{"ca_lam_viec": …}``) để đưa thẳng vào
``core.shifts.ca_tu_settings`` như cũ.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from clinicai.core.clock import CLINIC_TZ, hom_nay_vn
from clinicai.core.shifts import ca_cua_phut, ca_tu_settings

_DOC_SQL = """
SELECT coalesce(
         (SELECT jsonb_build_object('ca_lam_viec', g.ca_lam_viec)
            FROM public.gio_ca_hieu_luc g
           WHERE g.clinic_id = c.id AND g.tu_ngay <= $2::date
           ORDER BY g.tu_ngay DESC LIMIT 1),
         c.settings)
  FROM public.clinic c
 WHERE c.id = $1::uuid
"""


def ca_cua_gio(luc: datetime, settings: Any) -> str:
    """Ca chứa một mốc giờ (giờ VN) — cùng luật ``khung_chot_ca``: khe trống thuộc ca
    trước, trước ca đầu thuộc ca đầu."""
    v = luc.astimezone(CLINIC_TZ)
    return ca_cua_phut(v.hour * 60 + v.minute, ca_tu_settings(settings))


async def settings_ca_ngay(conn: Any, clinic_id: str, ngay: date | None) -> Any:
    """Giờ ca có hiệu lực NGÀY ``ngay`` (dạng ``clinic.settings``). ``None`` hoặc
    ngày trước mọi mốc → giờ hiện tại; không ném."""
    return await conn.fetchval(_DOC_SQL, clinic_id, ngay)


async def luu_gio_ca(
    conn: Any, clinic_id: str, ca_lam_viec: Mapping[str, Any], boi: str | None
) -> None:
    """Lưu giờ ca mới, hiệu lực TỪ HÔM NAY: dòng ``gio_ca_hieu_luc`` hôm nay + giờ
    hiện tại ở ``clinic.settings``. Gọi trong giao dịch đã khoá dòng phòng khám.
    Lần sửa đầu tiên (chưa có dòng nào) giữ giờ cũ làm mốc gốc 2000-01-01, để ngày
    trước hôm nay vẫn đọc giờ cũ."""
    moi = json.dumps(dict(ca_lam_viec), ensure_ascii=False)
    await conn.execute(
        "INSERT INTO public.gio_ca_hieu_luc (clinic_id, tu_ngay, ca_lam_viec)"
        " SELECT c.id, DATE '2000-01-01', c.settings -> 'ca_lam_viec'"
        " FROM public.clinic c WHERE c.id = $1::uuid"
        " ON CONFLICT (clinic_id, tu_ngay) DO NOTHING",
        clinic_id,
    )
    await conn.execute(
        "INSERT INTO public.gio_ca_hieu_luc (clinic_id, tu_ngay, ca_lam_viec, boi)"
        " VALUES ($1::uuid, $2::date, $3::jsonb, $4::uuid)"
        " ON CONFLICT (clinic_id, tu_ngay) DO UPDATE SET"
        " ca_lam_viec = EXCLUDED.ca_lam_viec, boi = EXCLUDED.boi, luc = now()",
        clinic_id,
        hom_nay_vn(),
        moi,
        boi,
    )
    await conn.execute(
        "UPDATE public.clinic SET settings = jsonb_set(coalesce(settings, '{}'::jsonb),"
        " '{ca_lam_viec}', $2::jsonb, true), updated_at = now() WHERE id = $1::uuid",
        clinic_id,
        moi,
    )
