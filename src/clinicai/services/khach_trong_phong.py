"""Khách nào thuộc màn của phòng trong MỘT NGÀY — một câu hỏi, một chỗ trả lời.

Bẫy đã cắn (22/12): khách còn món chưa làm của lượt hôm trước, quầy thu món ấy rồi
xếp phòng. Chỗ chờ gắn vào lượt CŨ, mà màn phòng chỉ lấy khách check-in hôm nay →
máy ghi "đang chờ ở phòng siêu âm" còn phòng siêu âm thấy 0 khách. Nên ngoài khách
check-in ngày ấy còn có khách được XẾP VÀO PHÒNG ngày ấy. Chỗ chờ bỏ quên từ hôm
trước thì không: đó là khách đã về mà chưa ai check-out.
"""

from __future__ import annotations

_NGAY_VN = "({cot} AT TIME ZONE 'Asia/Ho_Chi_Minh')::date"


def trong_ngay_sql(ngay: str) -> str:
    """Điều kiện SQL cho dòng có lượt ``v`` và chỗ chờ ``q`` (``q`` có thể NULL).
    ``ngay`` là biểu thức SQL kiểu date do code viết, không phải chữ người dùng."""
    check_in = _NGAY_VN.format(cot="v.checked_in_at")
    xep_phong = _NGAY_VN.format(cot="q.created_at")
    return f"({check_in} = {ngay} OR (q.lane = 'ROOM' AND {xep_phong} = {ngay}))"


def con_hien_sql(la_hom_nay: str) -> str:
    """Chỗ chờ ``q`` (chỉ định ``o``) có còn thẻ trên màn phòng không. ``la_hom_nay``
    là biểu thức SQL kiểu boolean do code viết: ngày đang xem có phải hôm nay."""
    return f"""(q.status IN ('blocked', 'waiting', 'called', 'serving', 'done')
        -- Ngày cũ: cả chỗ chờ khách đã về (`left`) — quay lại làm / sửa được
        -- (Tuyền 29/09/2026).
        OR (q.status = 'left' AND NOT {la_hom_nay})
        -- NHẬN CHÉO: khách đã sang phòng khác mà lần làm ở phòng này còn mở — thẻ
        -- vẫn ở đây tới khi phòng bấm Xong / Gián đoạn (chỗ chờ mới nhất của chỉ
        -- định, đúng phòng của chỉ định).
        OR (q.status = 'cancelled' AND q.reason = 'SERVICE'
            AND o.execution_status = 'IN_PROGRESS'
            AND o.room_id = q.room_id
            AND q.id = (SELECT q2.id FROM queue_entry q2
                         WHERE q2.clinic_id = q.clinic_id
                           AND q2.reason = 'SERVICE'
                           AND q2.ref_id = q.ref_id
                         ORDER BY q2.updated_at DESC LIMIT 1)))"""


HOM_NAY_NGAY_SQL = _NGAY_VN.format(cot="now()")
HOM_NAY_SQL = trong_ngay_sql(HOM_NAY_NGAY_SQL)


def the_o_phong_sql(ngay: str) -> str:
    """Câu đọc ``($1 phòng khám, $2 các chỉ định)``: mở màn phòng của từng chỉ định ở
    ngày ``ngay`` (biểu thức trên lượt ``v``) thì có thẻ không — đúng hai điều kiện
    màn phòng dùng. ``con_the`` = ngay bây giờ; ``mai_con_the`` = khi ngày ấy đã qua
    (thẻ của khách vừa về chỉ hiện lại từ hôm sau). Chỉ định không có dòng = phòng
    chưa từng có thẻ.

    Đọc cả loạt trong MỘT câu nối, không EXISTS từng dòng: `queue_entry` không có chỉ
    mục theo chỉ định, hỏi từng dòng là quét cả bảng mỗi lần."""
    return f"""
SELECT o.id::text AS order_id,
       bool_or({con_hien_sql(f"({ngay} = {HOM_NAY_NGAY_SQL})")}) AS con_the,
       bool_or({con_hien_sql("false")}) AS mai_con_the
  FROM public.service_order o
  JOIN public.visit v ON v.clinic_id = o.clinic_id AND v.visit_id = o.visit_id
  JOIN public.queue_entry q
    ON q.clinic_id = o.clinic_id AND q.visit_id = o.visit_id
   AND q.reason = 'SERVICE' AND q.ref_id = o.id
   AND q.lane = 'ROOM' AND q.room_id = o.room_id
 WHERE o.clinic_id = $1::uuid AND o.id = ANY($2::uuid[])
   AND {trong_ngay_sql(ngay)}
 GROUP BY o.id"""


__all__ = [
    "HOM_NAY_SQL",
    "con_hien_sql",
    "the_o_phong_sql",
    "trong_ngay_sql",
]
