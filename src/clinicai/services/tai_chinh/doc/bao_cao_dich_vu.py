"""Doanh thu theo TỪNG dịch vụ của một kỳ — cùng sổ, cùng luật với ``doanh_thu_ky``.

Mỗi dòng sổ ``so_doanh_thu`` thuộc đúng MỘT dịch vụ (``khoa``) nên tổng các dịch vụ
luôn bằng tổng doanh thu (AC13). Dòng không dò ra được danh mục vẫn có khoá dự phòng
theo loại nguồn — không dòng nào rơi mất.

Khoá gom theo ID / MÃ, không theo tên (tên dịch vụ đổi được):

    DICH_VU:dv:<service_code>          chỉ định (buổi liệu trình: LIEU_TRINH:dv:…)
    DICH_VU:phu_thu:<phu_thu_mau_id>   phụ thu đi kèm
    KHAM:gia:<service_price_id>        dịch vụ khám đã chọn
    KHAM:loai_kham:<service_type_id>   phí khám mặc định của lượt
    THUOC:thuoc:<drug_catalog_id>
    VAT_TU:gia:<service_price_id>

Báo cáo cuối ngày có ``bao_cao_hang_hoa.doanh_thu_hang_hoa`` gom phụ thu / vật tư /
phí khám theo TÊN đã chụp và chỉ trả số thuần; ở đây cần khoá ổn định để bấm xuống
dòng sổ nên đọc riêng.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

import asyncpg

from clinicai.services.dich_vu_ten import ten_hien_hanh_theo_ma
from clinicai.services.tai_chinh.doc.doanh_thu import gom_doanh_thu

#: ``nguon_id`` là text đa hình: chỉ ép uuid khi đúng dạng, dòng lạ không làm vỡ câu.
_UUID = "'^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'"


def _ma_nguon(loai: str) -> str:
    return (
        f"CASE WHEN d.nguon_loai = '{loai}' AND d.nguon_id ~ {_UUID}"
        " THEN d.nguon_id::uuid END"
    )


#: Dòng sổ trong ``[$2, $3)`` kèm khoá dịch vụ, mã dịch vụ (để lấy tên hiện hành) và
#: tên dự phòng. Dùng chung cho bảng tổng và danh sách dòng (``truy_nguon``).
DONG_SO_SQL = f"""
SELECT d.id, d.seq, d.luc, d.loai, d.nhom, d.so_tien, d.visit_id, d.clinic_patient_id,
       d.su_kien_ten, d.nguon_loai, d.nguon_id, so.service_code AS ma,
       d.nhom || ':' || CASE d.nguon_loai
           WHEN 'service_order' THEN
               coalesce('dv:' || so.service_code, 'dv_ten:' || so.service_name)
           WHEN 'phu_thu' THEN
               coalesce('phu_thu:' || pt.phu_thu_mau_id, 'phu_thu_ten:' || pt.ten)
           WHEN 'prescription' THEN
               coalesce('thuoc:' || rx.drug_catalog_id,
                        'thuoc_ten:' || rx.drug_name_raw)
           WHEN 'vat_tu' THEN 'gia:' || vt.service_price_id
           ELSE coalesce('gia:' || gia.id, 'loai_kham:' || lk.id)
       END AS khoa_do,
       d.nhom || ':khac:' || d.nguon_loai AS khoa_khac,
       CASE d.nguon_loai
           WHEN 'service_order' THEN so.service_name
           WHEN 'phu_thu' THEN coalesce(ptm.ten, pt.ten)
           WHEN 'prescription' THEN coalesce(dc.name_base, rx.drug_name_raw)
           WHEN 'vat_tu' THEN coalesce(gia.name, vt.ten)
           ELSE coalesce(gia.name, lk.name)
       END AS ten
  FROM public.so_doanh_thu d
  LEFT JOIN public.service_order so
    ON so.clinic_id = d.clinic_id AND so.id = {_ma_nguon("service_order")}
  LEFT JOIN public.luot_phu_thu pt
    ON pt.clinic_id = d.clinic_id AND pt.id = {_ma_nguon("phu_thu")}
  LEFT JOIN public.phu_thu_mau ptm
    ON ptm.clinic_id = pt.clinic_id AND ptm.id = pt.phu_thu_mau_id
  LEFT JOIN public.luot_vat_tu vt
    ON vt.clinic_id = d.clinic_id AND vt.id = {_ma_nguon("vat_tu")}
  LEFT JOIN public.visit v
    ON v.clinic_id = d.clinic_id AND v.visit_id = d.visit_id
  LEFT JOIN public.appointment ah
    ON ah.clinic_id = v.clinic_id AND ah.id = v.appointment_id
  -- rx:gom-ca-lich-su: dòng sổ của thuốc đã đính chính vẫn phải ra tên thuốc
  LEFT JOIN public.prescription rx
    ON rx.clinic_id = d.clinic_id AND rx.id = {_ma_nguon("prescription")}
  LEFT JOIN public.drug_catalog dc
    ON dc.clinic_id = d.clinic_id AND dc.id = rx.drug_catalog_id
  LEFT JOIN public.service_price gia
    ON gia.clinic_id = d.clinic_id
   AND gia.id = CASE
       WHEN d.nguon_loai = 'vat_tu' THEN vt.service_price_id
       WHEN d.nguon_loai = 'exam' AND split_part(d.nguon_id, '-selected-', 2) ~ {_UUID}
           THEN split_part(d.nguon_id, '-selected-', 2)::uuid END
  LEFT JOIN public.service_type lk
    ON d.nguon_loai = 'exam' AND gia.id IS NULL AND lk.clinic_id = d.clinic_id
   AND lk.id = coalesce(v.service_type_id, ah.service_type_id)
 WHERE d.clinic_id = $1::uuid AND d.luc >= $2 AND d.luc < $3 AND d.loai <> 'DAU_KY'
"""

_THEO_DICH_VU_SQL = f"""
SELECT coalesce(x.khoa_do, x.khoa_khac) AS khoa, x.nhom, x.loai, max(x.ma) AS ma,
       (array_agg(x.ten ORDER BY x.seq DESC)
            FILTER (WHERE x.ten IS NOT NULL))[1] AS ten,
       sum(x.so_tien) AS tien, count(*) AS so_dong
  FROM ({DONG_SO_SQL}) x
 GROUP BY 1, x.nhom, x.loai
"""

KHONG_TEN = "Không rõ tên"


def gom_dich_vu(
    dong: Iterable[Mapping[str, Any]], ten_theo_ma: Mapping[str, str]
) -> list[dict[str, Any]]:
    """Dòng (khoá, nhóm, loại, tiền) → một ô mỗi dịch vụ, thuần lớn trước. Thuần.

    Gộp / giảm trừ / thuần theo đúng ``gom_doanh_thu``. ``so_lan`` = số lần GHI NHẬN,
    ``so_lan_dao`` = số lần đảo (hoàn tác làm xong, huỷ phiếu thuốc)."""
    theo: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for r in dong:
        theo[str(r["khoa"])].append(r)
    out: list[dict[str, Any]] = []
    for khoa, ds in theo.items():
        ma = next((str(r["ma"]) for r in ds if r["ma"]), None)
        chup = next((str(r["ten"]) for r in ds if r["ten"]), KHONG_TEN)
        dem = {str(r["loai"]): int(r["so_dong"]) for r in ds}
        out.append(
            {
                "khoa": khoa,
                "nhom": str(ds[0]["nhom"]),
                "ten": ten_theo_ma.get(ma or "", chup),
                "so_lan": dem.get("GHI_NHAN", 0),
                "so_lan_dao": dem.get("DAO", 0),
                **gom_doanh_thu(ds)["tong"],
            }
        )
    return sorted(out, key=lambda o: (-o["thuan"], o["ten"], o["khoa"]))


async def doanh_thu_theo_dich_vu(
    conn: asyncpg.Connection, *, clinic_id: str, tu: datetime, den: datetime
) -> list[dict[str, Any]]:
    """Mọi dịch vụ có dòng sổ trong ``[tu, den)`` — đủ, không cắt (AC13)."""
    rows = await conn.fetch(_THEO_DICH_VU_SQL, clinic_id, tu, den)
    ten = await ten_hien_hanh_theo_ma(conn, clinic_id, [r["ma"] for r in rows])
    return gom_dich_vu(rows, ten)


__all__ = ["DONG_SO_SQL", "KHONG_TEN", "doanh_thu_theo_dich_vu", "gom_dich_vu"]
