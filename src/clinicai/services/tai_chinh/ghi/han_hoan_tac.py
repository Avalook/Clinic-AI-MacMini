"""Hạn của "Hoàn tác lần thu" — M7 (Tuyền chốt 22/12/2026, kế hoạch tài chính chặng 5).

Hoàn tác (huỷ phiếu đã thu, "thu nhầm, trả lại ngay") chỉ được TRONG NGÀY thu (giờ
Việt Nam) và khi CA của lần thu CHƯA CHỐT. Quá hạn thì trả tiền cho khách đi đường
Hoàn tiền, hoặc "Khách không làm dịch vụ này" (tiền vào ví), có lý do. Hạn theo ngày
thêm 23/12/2026: phòng khám không chốt ca nên chỉ dựa vào chốt ca thì hạn không bao
giờ tới. Thay luật 01/10 "mọi lần thu hoàn tác được, không hạn".

Ca của lần thu xét theo cùng mệnh đề báo cáo dùng để xếp phiếu vào ca
(``chot_so_ca_service.KHOA_TRUOC_SQL``, cơ sở = cơ sở của lượt), để "ca đã chốt"
ở nút và ở báo cáo là một. Ca đang MỞ KHOÁ (quản lý mở có lý do) thì hoàn tác lại
được, nhưng chỉ trong ngày thu: sang ngày khác thì luật ngày thắng.

Lần chuyển khoản CHỜ XÁC MINH không bị chặn: tiền chưa về, huỷ lần chờ không
đổi số đã thu của ca nào.

Kẽ tranh chấp đã biết: chốt ca cùng lúc với một lệnh huỷ phiếu không khoá nhau
(chốt không khoá phiếu). Cửa sổ là một giao dịch; nếu lọt thì báo cáo đã có sẵn
nhãn "điều chỉnh ca trước" cho đúng trường hợp này.
"""

from __future__ import annotations

import asyncpg

from clinicai.api.exceptions import ConflictError
from clinicai.services.chot_so_ca_service import KHOA_TRUOC_SQL

CAU_QUA_CA = (
    "Lần thu này đã qua ngày hoặc ca đã chốt — không hoàn tác được nữa. Muốn trả tiền"
    " cho khách thì dùng Hoàn tiền, hoặc “Khách không làm dịch vụ này” (tiền vào ví"
    " khách)."
)

_QUA_CA_SQL = (
    """
SELECT pc.payment_cycle_id::text AS id
  FROM public.payment_cycle pc
  JOIN public.visit v ON v.visit_id = pc.visit_id AND v.clinic_id = pc.clinic_id
  LEFT JOIN public.appointment ah
    ON ah.id = v.appointment_id AND ah.clinic_id = v.clinic_id
 WHERE pc.clinic_id = $1::uuid AND pc.payment_cycle_id = ANY($2::uuid[])
   AND pc.status = 'PAID' AND pc.paid_at IS NOT NULL
   AND ((pc.paid_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date
          <> (now() AT TIME ZONE 'Asia/Ho_Chi_Minh')::date
        OR """
    + KHOA_TRUOC_SQL.format(
        clinic="pc.clinic_id",
        co_so="coalesce(v.location_id, ah.location_id)",
        luc="pc.paid_at",
        moc="now()",
    )
    + ")"
)


async def lan_thu_qua_ca(
    conn: asyncpg.Connection, clinic_id: str, ids: list[str]
) -> set[str]:
    """Các lần thu (trong ``ids``) ĐÃ THU mà đã qua ngày, hoặc ca đang chốt."""
    if not ids:
        return set()
    return {r["id"] for r in await conn.fetch(_QUA_CA_SQL, clinic_id, ids)}


async def chan_qua_ca(
    conn: asyncpg.Connection, clinic_id: str, payment_cycle_id: str
) -> None:
    """409 câu tiếng Việt nếu lần thu đã quá hạn hoàn tác. Gọi TRONG giao dịch huỷ
    phiếu, sau khi đã khoá lần thu."""
    if await lan_thu_qua_ca(conn, clinic_id, [payment_cycle_id]):
        raise ConflictError(CAU_QUA_CA)


__all__ = ["CAU_QUA_CA", "chan_qua_ca", "lan_thu_qua_ca"]
