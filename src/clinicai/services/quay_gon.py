"""Bảng quầy dịch vụ: tính đủ mọi lượt, nhưng chỉ GỬI lượt màn có hiện (25/12/2026).

Đo trên dữ liệu 24/12: 844 lượt / 2,5 MB mỗi lần tải, chỉ 21 lượt chờ thu. 792 lượt
cũ được gom vì sổ ghi phòng khám còn nợ khách (thuốc chưa ghi giao, dịch vụ chưa làm)
— quầy không có nút cho chúng và màn không vẽ, chỉ cộng vào "(N lượt đã thu xong)".

KHÔNG cắt ở câu SQL gom ứng viên: thử cắt theo loại khoản thì rơi mất một khách còn
chỉ định 1,7 triệu chưa thu (đang được giữ nhờ đúng cái vế ấy). Phải tính xong hoá đơn
mới biết ai chờ thu, nên bước này chạy SAU CÙNG và chỉ bỏ lượt đã chắc là không hiện.
"""

from __future__ import annotations

from typing import Any


def bo_luot_khong_hien(out: dict[str, Any]) -> dict[str, Any]:
    """Bỏ lượt ĐÃ VỀ mà quầy dịch vụ không hiện ở khối nào; đếm vào ``dem.luot_an``.

    Các khối của màn: chờ thu (``cho_thu``) · đã thu chờ vào phòng (``xep_phong``) ·
    khách đã bỏ dịch vụ (``tick_lai``). Khách còn ở phòng khám luôn giữ.
    """
    giu: list[dict[str, Any]] = []
    bo: list[dict[str, Any]] = []
    for i in out["items"]:
        hien = i["cho_thu"] or i.get("xep_phong") or i["tick_lai"]
        (giu if hien or not i["da_ve"] else bo).append(i)
    an = {i["visit_id"] for i in bo}
    out["items"] = giu
    out["paid"] = [p for p in out["paid"] if p["visit_id"] not in an]
    # Màn chỉ đếm lượt CÓ khoản dịch vụ vào "đã thu xong".
    out["dem"]["luot_an"] = len([i for i in bo if i["services"]])
    return out
