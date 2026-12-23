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


HOM_NAY_SQL = trong_ngay_sql(_NGAY_VN.format(cot="now()"))

__all__ = ["HOM_NAY_SQL", "trong_ngay_sql"]
