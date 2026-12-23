"""Canh gác tài chính mỗi đêm (kế hoạch tài chính chặng 4, mục 1 và 4.6).

Hai phép kiểm, chạy trong vòng canh gác (``canh_gac.mot_vong``) nhưng chỉ TÍNH
một lần mỗi ngày (cho ngày hôm qua, giờ VN) — phép cân đọc cả sổ nên không chạy
mỗi phút. Các phút còn lại trả ``co_chuyen=None``: giữ nguyên cảnh báo, không
cộng dồn.

- ``tai_chinh_khong_can``: phương trình cân lệch ở khách nào đó
  (``tai_chinh/doc/tong_hop.lech_tu_moc``) = có đường ghi tiền / doanh thu /
  nghĩa vụ thiếu sự kiện. Chi tiết khách: màn tổng hợp (quyền tài chính đầy đủ).
  Kèm hai thứ phép cân không thấy vì hai sổ cùng thiếu (T1): việc hỏng chưa vào sổ,
  và khách có sổ khác số tính lại từ phiếu (``tai_chinh/doi_nguon``).
- ``vi_khach_am``: ví khách âm (đường khôi phục chưa gọi ``chan_vi_am`` — kế
  hoạch 6, việc mang sang của 3c).

Nội dung chỉ SỐ ĐẾM và SỐ TIỀN — không tên khách (cảnh báo có thể đi Telegram).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, time, timedelta

import asyncpg
import structlog

from clinicai.core.clock import CLINIC_TZ, hom_nay_vn
from clinicai.services.canh_gac import KetQuaKiem
from clinicai.services.tai_chinh.doc.tong_hop import lech_tu_moc
from clinicai.services.tai_chinh.doc.viec_thieu import chua_vao_so
from clinicai.services.tai_chinh.doi_nguon import khach_lech_nguon

logger = structlog.get_logger()

MA_KHONG_CAN = "tai_chinh_khong_can"
MA_VI_AM = "vi_khach_am"

#: Ngày đã tính → kết quả (mỗi tiến trình tính một lần / ngày).
_DA_TINH: dict[date, list[KetQuaKiem]] = {}

_VI_AM_SQL = """
SELECT count(*) AS so_khach, coalesce(sum(vi), 0) AS tong
  FROM (SELECT clinic_patient_id, sum(so_du_vi) AS vi
          FROM (SELECT DISTINCT ON (clinic_patient_id, phan) clinic_patient_id,
                       so_du_vi
                  FROM public.so_nghia_vu
                 WHERE clinic_id = $1::uuid
                 ORDER BY clinic_patient_id, phan, seq DESC) cuoi
         GROUP BY clinic_patient_id
        HAVING sum(so_du_vi) < 0) am
"""


def danh_gia_tai_chinh(
    ngay: date,
    lech: dict[str, dict[str, int]],
    vi_am: dict[str, tuple[int, int]],
    thieu: Mapping[str, tuple[int, int]] | None = None,
) -> list[KetQuaKiem]:
    """HÀM THUẦN. ``lech``: {clinic: {khách: lệch}}; ``vi_am``: {clinic: (số khách,
    tổng âm)}; ``thieu``: {clinic: (việc hỏng chưa vào sổ, khách có sổ khác số tính
    lại)}. Không có chuyện → kết quả ``co_chuyen=False`` (đóng cảnh báo cũ)."""
    so_khach = sum(len(v) for v in lech.values())
    tong = sum(sum(v.values()) for v in lech.values())
    hong = sum(n for n, _ in (thieu or {}).values())
    khac = sum(n for _, n in (thieu or {}).values())
    them = (f" {hong} việc chưa vào sổ." if hong else "") + (
        f" {khac} khách có số trong sổ khác số tính lại từ phiếu." if khac else ""
    )
    am_khach = sum(n for n, _ in vi_am.values())
    am_tong = sum(t for _, t in vi_am.values())
    return [
        KetQuaKiem(
            MA_KHONG_CAN,
            "warning",
            so_khach + hong + khac > 0,
            f"Sổ tài chính ngày {ngay:%d/%m/%Y} không cân ở {so_khach} khách "
            f"(tổng lệch {tong:,}đ) — có đường ghi thiếu sự kiện. Xem màn tổng hợp."
            f"{them}",
        ),
        KetQuaKiem(
            MA_VI_AM,
            "warning",
            am_khach > 0,
            f"{am_khach} khách có ví âm (tổng {am_tong:,}đ).",
        ),
    ]


async def kiem_tai_chinh(
    conn: asyncpg.Connection, hom_nay: date | None = None
) -> list[KetQuaKiem]:
    """Lần đầu mỗi ngày: tính cho hôm qua. Các lần sau: giữ nguyên trạng thái.
    Không bao giờ ném — lỗi ở đây không được kéo mất các phép kiểm khác của vòng;
    lỗi cũng được nhớ cho ngày ấy để không đọc lại cả sổ mỗi phút."""
    ngay = (hom_nay or hom_nay_vn()) - timedelta(days=1)
    if ngay in _DA_TINH:
        return [KetQuaKiem(k.ma, k.muc, None, k.noi_dung) for k in _DA_TINH[ngay]]
    try:
        kq = await _tinh_ngay_tai_chinh(conn, ngay)
    except Exception:  # noqa: BLE001 — canh gác hỏng không được làm chết vòng
        logger.exception("canh_gac_tai_chinh_hong", ngay=str(ngay))
        kq = []
    _DA_TINH.clear()
    _DA_TINH[ngay] = kq
    return kq


async def _tinh_ngay_tai_chinh(
    conn: asyncpg.Connection, ngay: date
) -> list[KetQuaKiem]:
    tu = datetime.combine(ngay, time(0), CLINIC_TZ)
    den = tu + timedelta(days=1)
    lech: dict[str, dict[str, int]] = {}
    vi_am: dict[str, tuple[int, int]] = {}
    thieu: dict[str, tuple[int, int]] = {}
    for phong_kham in await conn.fetch("SELECT id::text FROM public.clinic"):
        cid = str(phong_kham["id"])
        lech[cid] = await lech_tu_moc(conn, cid, tu=tu, den=den)
        r = await conn.fetchrow(_VI_AM_SQL, cid)
        vi_am[cid] = (int(r["so_khach"]), int(r["tong"])) if r else (0, 0)
        chua = await chua_vao_so(conn, cid, den)
        thieu[cid] = (
            chua["hong"] + chua["luot_dau_ky_hong"],
            len(await khach_lech_nguon(conn, cid, tu=tu, den=den)),
        )
    return danh_gia_tai_chinh(ngay, lech, vi_am, thieu)


__all__ = ["MA_KHONG_CAN", "MA_VI_AM", "danh_gia_tai_chinh", "kiem_tai_chinh"]
