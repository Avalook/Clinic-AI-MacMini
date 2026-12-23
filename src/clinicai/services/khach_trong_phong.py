"""Khách nào thuộc màn của phòng trong MỘT NGÀY — một câu hỏi, một chỗ trả lời.

Bẫy đã cắn (22/12): khách còn món chưa làm của lượt hôm trước, quầy thu món ấy rồi
xếp phòng. Chỗ chờ gắn vào lượt CŨ, mà màn phòng chỉ lấy khách check-in hôm nay →
máy ghi "đang chờ ở phòng siêu âm" còn phòng siêu âm thấy 0 khách. Nên ngoài khách
check-in ngày ấy còn có khách được XẾP VÀO PHÒNG ngày ấy. Chỗ chờ bỏ quên từ hôm
trước thì không: đó là khách đã về mà chưa ai check-out.

"Xếp vào phòng ngày ấy" có hai dấu vết, thiếu một là sót khách: chỗ chờ MỚI
(``q.created_at``), hoặc chỗ chờ cũ được ĐỔI sang phòng này — `_xep_hang` sửa tại
chỗ, giữ nguyên ngày cũ, chỉ ``service_order.assigned_at`` ghi ngày đổi.
"""

from __future__ import annotations

import asyncpg

_NGAY_VN = "({cot} AT TIME ZONE 'Asia/Ho_Chi_Minh')::date"


def trong_ngay_sql(ngay: str) -> str:
    """Điều kiện SQL cho dòng có lượt ``v`` và chỗ chờ ``q`` (``q`` có thể NULL).
    ``ngay`` là biểu thức SQL kiểu date do code viết, không phải chữ người dùng."""
    check_in = _NGAY_VN.format(cot="v.checked_in_at")
    cho_moi = _NGAY_VN.format(cot="q.created_at")
    cham_cuoi = _NGAY_VN.format(cot="q.updated_at")
    doi_phong = _NGAY_VN.format(cot="xp.assigned_at")
    # `cham_cuoi` chỉ để nhanh: chỗ không ai chạm từ trước ngày ấy thì khỏi tra
    # chỉ định (bảng chỗ chờ giữ cả các ngày cũ).
    return (
        f"({check_in} = {ngay} OR (q.lane = 'ROOM' AND {cham_cuoi} >= {ngay}"
        f" AND ({cho_moi} = {ngay} OR EXISTS (SELECT 1 FROM service_order xp"
        " WHERE xp.id = q.ref_id AND xp.clinic_id = q.clinic_id"
        f" AND xp.room_id = q.room_id AND {doi_phong} = {ngay}))))"
    )


def trong_ngay_nhanh_sql(ngay: str) -> str:
    """Cùng kết quả với `trong_ngay_sql`, cho câu đọc CẢ bảng chỗ chờ: chặn trước
    bằng tập chỗ chờ có thể thuộc ngày ấy, để máy không ghép mọi ngày cũ với mọi
    bảng rồi mới lọc. ``$1`` phải là phòng khám. Viết ``= ANY (ARRAY(…))`` có chủ
    ý: ``IN (…)`` làm Postgres đoán sai số dòng, chậm gấp bốn (đo 24/12)."""
    check_in = _NGAY_VN.format(cot="v1.checked_in_at")
    cham_cuoi = _NGAY_VN.format(cot="q2.updated_at")
    return (
        "q.id = ANY (ARRAY(SELECT q1.id FROM visit v1 JOIN queue_entry q1"
        " ON q1.visit_id = v1.visit_id AND q1.clinic_id = v1.clinic_id"
        f" WHERE v1.clinic_id = $1::uuid AND {check_in} = {ngay}"
        " UNION ALL SELECT q2.id FROM queue_entry q2"
        " WHERE q2.clinic_id = $1::uuid AND q2.lane = 'ROOM'"
        f" AND {cham_cuoi} >= {ngay})) AND {trong_ngay_sql(ngay)}"
    )


HOM_NAY_SQL = trong_ngay_sql(_NGAY_VN.format(cot="now()"))


async def ghi_chon_lai_hom_nay(
    conn: asyncpg.Connection, clinic_id: str, order_id: str, staff_id: str | None
) -> None:
    """Quầy chọn lại ĐÚNG phòng đã xếp từ hôm trước: ghi mốc xếp phòng hôm nay để
    phòng thấy khách. Không phải đổi phòng nên không đụng số phiên bản xếp phòng,
    không phát sự kiện. Phòng xếp trong hôm nay rồi thì không ghi gì."""
    await conn.execute(
        f"""
        WITH lai AS (
            UPDATE service_order
               SET assigned_at = now(), assigned_by = $3::uuid,
                   version = version + 1, updated_at = now()
             WHERE clinic_id = $1::uuid AND id = $2::uuid
               AND {_NGAY_VN.format(cot="assigned_at")}
                   < {_NGAY_VN.format(cot="now()")}
            RETURNING id)
        UPDATE queue_entry q SET version = q.version + 1, updated_at = now()
          FROM lai
         WHERE q.clinic_id = $1::uuid AND q.ref_id = lai.id
           AND q.reason = 'SERVICE'
           AND q.status NOT IN ('done', 'left', 'cancelled')
        """,
        clinic_id,
        order_id,
        staff_id,
    )


__all__ = [
    "HOM_NAY_SQL",
    "ghi_chon_lai_hom_nay",
    "trong_ngay_nhanh_sql",
    "trong_ngay_sql",
]
