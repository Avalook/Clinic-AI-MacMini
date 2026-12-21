"""TIỀN THỪA Ở QUẦY — xử lý tới nơi (Tuyền chốt phần E, 06/10/2026).

Tiền thừa = khoản đã thu cho chỉ định nay đã bỏ / không làm, hoặc dịch vụ khám
đã thu nay bỏ tick (E7), trừ phần đã hoàn. Trước đây tiền thừa chỉ hiện ở quầy:
check-out không hỏi, báo cáo không có, sang hôm sau là mất dấu (E2).

Nay:
  * **Hoàn tiền thừa** (`hoan_tien_thua`): quầy bấm một nút, máy hoàn ĐÚNG số
    còn thừa của từng dòng hoá đơn, mặc định theo hình thức khách đã trả của
    lần thu gốc (đổi được) — không gõ số tuỳ ý. Ai có lego
    Thu tiền dịch vụ làm được (E2b, thay luật tạm chỉ Quản lý).
  * **Check-out** (`tien_thua_khi_ve`): hộp check-out báo tiền thừa đã vào ví
    khách và cho hoàn ngay nếu khách muốn — KHÔNG chặn check-out (Tuyền chốt
    21/12, tài chính 3d: tiền thừa tự nằm trong ví, quản lý hoàn sau ở màn Nợ
    và ví). "Giữ lại" (bảng `tien_thua_giu_lai`) đã bỏ: bảng chỉ còn là lịch sử
    cho báo cáo cũ đọc (`giu_lai_dang_co`), Postgres cấm ghi thêm.

Luật ở đây; TSX chỉ vẽ hộp và gửi lệnh.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any
from uuid import UUID

import asyncpg

#: Dòng hoá đơn ĐÃ THU còn tiền thừa — theo lượt của CHỈ ĐỊNH (mang sang vẫn
#: là của lượt đang giữ chỉ định) hoặc theo lượt của dòng tiền khám.
#:
#: ĐI TỪ LƯỢT HỎI rồi mới tới dòng hoá đơn (14/10/2026): bản cũ dựng cả bảng
#: dòng hoá đơn ĐÃ THU của phòng khám rồi mới lọc theo lượt ở cuối (điều kiện
#: nằm trên `o.visit_id::text` và `OR` hai nhánh nên không đẩy xuống được),
#: lại nối `service_order` bằng `o.id::text = …` (ép kiểu → không dùng được
#: chỉ mục) — mỗi lần quét + sắp xếp ~35k chỉ định, 171 ms × 67k lần ở prod.
#: Nay mỗi nhánh bắt đầu từ lượt (`idx_service_order_visit`,
#: `idx_payment_bill_line_visit`) và nối dòng hoá đơn bằng
#: `idx_payment_bill_line_nguon`. Ba nhánh loại trừ
#: nhau theo `source_type` nên `UNION ALL` không đổi tập dòng. KẾT QUẢ Y HỆT bản
#: cũ (test `test_tien_thua_dong_tuong_duong_db`).
_DONG_THUA_SQL = """
WITH nguon AS (
    -- (1) chỉ định đã huỷ / không làm của các lượt hỏi → dòng hoá đơn của nó
    SELECT bl.id AS line_pk, o.id::text AS order_id, o.visit_id::text AS visit_id,
           o.exec_status, o.cancel_reason, o.not_performed_reason
      FROM public.service_order o
      JOIN public.payment_bill_line bl
        ON bl.clinic_id = o.clinic_id AND bl.source_type = 'service_order'
       AND bl.source_id = o.id::text
     WHERE o.clinic_id = $1::uuid AND o.visit_id = ANY($2::uuid[])
       AND o.exec_status IN ('cancelled', 'not_performed')
       -- Buổi lẻ đã thu của liệu trình rồi huỷ: tiền GIỮ TRONG GÓI (31/10/2026).
       AND public.lieu_trinh_giu_tien_cua_chi_dinh(o.clinic_id, o.id) IS NULL
    UNION ALL
    -- (2) như (1) nhưng dòng là PHỤ THU gắn vào chỉ định
    SELECT bl.id, o.id::text, o.visit_id::text,
           o.exec_status, o.cancel_reason, o.not_performed_reason
      FROM public.service_order o
      JOIN public.luot_phu_thu p
        ON p.clinic_id = o.clinic_id AND p.service_order_id = o.id
      JOIN public.payment_bill_line bl
        ON bl.clinic_id = p.clinic_id AND bl.source_type = 'phu_thu'
       AND bl.source_id = p.id::text
     WHERE o.clinic_id = $1::uuid AND o.visit_id = ANY($2::uuid[])
       AND o.exec_status IN ('cancelled', 'not_performed')
    UNION ALL
    -- (3) tiền DỊCH VỤ KHÁM đã thu mà nay bỏ tick
    SELECT bl.id, NULL, NULL, NULL, NULL, NULL
      FROM public.payment_bill_line bl
     WHERE bl.clinic_id = $1::uuid AND bl.source_type = 'exam'
       AND bl.visit_id = ANY($2::uuid[])
       AND bl.source_id LIKE 'exam-%-selected-%'
       AND NOT EXISTS (
           SELECT 1 FROM public.luot_phi_kham k
            WHERE k.clinic_id = $1::uuid AND k.visit_id = bl.visit_id
              AND k.bo_luc IS NULL
              AND bl.source_id = 'exam-' || k.visit_id::text || '-selected-'
                                 || k.service_price_id::text)
), dong AS (
    SELECT bl.id::text AS line_id, bl.visit_id::text AS line_visit_id,
           bl.payment_cycle_id::text AS payment_cycle_id,
           -- Hình thức HIỆU LỰC (sau "Đổi hình thức"), không phải lúc bấm thu:
           -- thu nhầm TM rồi đổi sang CK thì hoàn mặc định phải là CK.
           hinh_thuc_hieu_luc(c.clinic_id, c.payment_cycle_id, c.method)
               AS hinh_thuc,
           bl.source_type,
           bl.source_id, bl.name_snapshot, bl.quantity, bl.line_total,
           n.order_id,
           coalesce(h.sl, 0) AS da_hoan_sl, coalesce(h.tien, 0) AS da_hoan,
           coalesce(n.visit_id, bl.visit_id::text) AS visit_id,
           n.exec_status, n.cancel_reason, n.not_performed_reason
      FROM nguon n
      JOIN public.payment_bill_line bl ON bl.id = n.line_pk
      JOIN public.payment_cycle c
        ON c.clinic_id = bl.clinic_id AND c.payment_cycle_id = bl.payment_cycle_id
      LEFT JOIN LATERAL (
           SELECT sum(l.quantity) AS sl, sum(l.amount) AS tien
             FROM public.payment_refund_line l
             JOIN public.payment_refund r
               ON r.refund_id = l.refund_id AND r.clinic_id = l.clinic_id
            WHERE l.clinic_id = bl.clinic_id AND l.payment_bill_line_id = bl.id
              AND r.status IN ('PENDING', 'COMPLETED')) h ON true
     WHERE bl.clinic_id = $1::uuid AND c.status = 'PAID'
       AND bl.billing_owner = 'CLINIC' AND bl.kind = 'dich_vu'
       AND bl.source_type IN ('service_order', 'phu_thu', 'exam')
)
SELECT d.*
  FROM dong d
 WHERE d.line_total - d.da_hoan > 0
 ORDER BY d.line_visit_id, d.payment_cycle_id, d.line_id
"""


def _uuid_chuan(visit_ids: list[str]) -> list[str]:
    """Chỉ giữ chuỗi đúng dạng uuid thường (``str(UUID(s)) == s``) — đúng tập
    có thể khớp phép so chuỗi ``visit_id::text`` của bản cũ. Rác bị bỏ, không ném."""
    out: list[str] = []
    for v in visit_ids:
        s = str(v)
        try:
            if str(UUID(s)) == s:
                out.append(s)
        except ValueError:
            continue
    return out


async def dong_tien_thua(
    conn: asyncpg.Connection, clinic_id: str, visit_ids: list[str]
) -> dict[str, list[dict[str, Any]]]:
    """Lượt → các DÒNG HOÁ ĐƠN còn tiền thừa (đủ để hoàn đúng từng dòng)."""
    ids = _uuid_chuan(visit_ids)
    if not ids:
        return {}
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in await conn.fetch(_DONG_THUA_SQL, clinic_id, ids):
        d = dict(r)
        out[d["visit_id"]].append(
            {
                "line_id": d["line_id"],
                "line_visit_id": d["line_visit_id"],
                "payment_cycle_id": d["payment_cycle_id"],
                "hinh_thuc": d["hinh_thuc"],
                "source_type": d["source_type"],
                "order_id": d["order_id"],
                "ten": d["name_snapshot"],
                "con_sl": Decimal(str(d["quantity"])) - Decimal(str(d["da_hoan_sl"])),
                "so_tien": int(d["line_total"]) - int(d["da_hoan"]),
                "loai": (
                    "BO_DICH_VU_KHAM"
                    if d["source_type"] == "exam"
                    else "BO_CHI_DINH"
                    if d["exec_status"] == "cancelled"
                    else "KHONG_LAM"
                ),
                "ly_do": (
                    d["cancel_reason"]
                    if d["exec_status"] == "cancelled"
                    else d["not_performed_reason"]
                ),
            }
        )
    return dict(out)


async def giu_lai_dang_co(
    conn: asyncpg.Connection, clinic_id: str, visit_ids: list[str]
) -> dict[str, dict[str, Any]]:
    """Lần "giữ lại tiền thừa" còn hiệu lực của các lượt."""
    if not visit_ids:
        return {}
    rows = await conn.fetch(
        """
        SELECT g.id::text, g.visit_id::text, g.so_tien, g.ly_do, g.luc,
               s.full_name AS boi
          FROM public.tien_thua_giu_lai g
          LEFT JOIN public.staff s ON s.id = g.boi
         WHERE g.clinic_id = $1::uuid AND g.visit_id::text = ANY($2::text[])
           AND g.huy_luc IS NULL
        """,
        clinic_id,
        [str(v) for v in visit_ids],
    )
    return {
        r["visit_id"]: {
            "id": r["id"],
            "so_tien": int(r["so_tien"]),
            "ly_do": r["ly_do"],
            "boi": r["boi"],
            "luc": r["luc"].isoformat() if r["luc"] else None,
        }
        for r in rows
    }


def tom_tat_khi_ve(dong: list[dict[str, Any]]) -> dict[str, Any]:
    """Hộp tiền thừa lúc check-out (chỉ báo, không chặn). Hàm thuần."""
    tong = sum(int(d["so_tien"]) for d in dong)
    # Hoàn mặc định theo hình thức khách đã trả (G4d, R6): hộp check-out ghi
    # rõ "hoàn X tiền mặt · Y chuyển khoản" trước khi bấm.
    theo_hinh_thuc: dict[str, int] = {}
    for d in dong:
        ht = str(d.get("hinh_thuc") or "CASH")
        theo_hinh_thuc[ht] = theo_hinh_thuc.get(ht, 0) + int(d["so_tien"])
    return {
        "tong": tong,
        "theo_hinh_thuc": theo_hinh_thuc,
        "dong": [
            {
                "ten": d["ten"],
                "so_tien": int(d["so_tien"]),
                "loai": d["loai"],
                "ly_do": d.get("ly_do"),
            }
            for d in dong
        ],
    }


async def tien_thua_khi_ve(
    conn: asyncpg.Connection, clinic_id: str, visit_id: str
) -> dict[str, Any]:
    dong = (await dong_tien_thua(conn, clinic_id, [visit_id])).get(visit_id, [])
    return tom_tat_khi_ve(dong)


_HOAN_TIEN_THUA_SQL = """
SELECT coalesce(sum(rl.amount), 0)
  FROM public.payment_refund_line rl
  JOIN public.payment_refund r
    ON r.refund_id = rl.refund_id AND r.clinic_id = rl.clinic_id
  JOIN public.payment_bill_line bl
    ON bl.id = rl.payment_bill_line_id AND bl.clinic_id = rl.clinic_id
  LEFT JOIN public.service_order o
    ON bl.source_type = 'service_order' AND o.clinic_id = bl.clinic_id
   AND o.id::text = bl.source_id
  LEFT JOIN public.luot_phu_thu p
    ON bl.source_type = 'phu_thu' AND p.clinic_id = bl.clinic_id
   AND p.id::text = bl.source_id
  LEFT JOIN public.service_order op
    ON op.clinic_id = p.clinic_id AND op.id = p.service_order_id
 WHERE rl.clinic_id = $1::uuid AND r.status IN ('PENDING', 'COMPLETED')
   AND bl.visit_id::text = ANY($2::text[])
   AND ((o.exec_status IN ('cancelled', 'not_performed')
         -- Hoàn dòng buổi lẻ mà gói đang giữ = hoàn tiền liệu trình, không
         -- phải hoàn tiền thừa.
         AND public.lieu_trinh_giu_tien_cua_chi_dinh(o.clinic_id, o.id) IS NULL)
        OR op.exec_status IN ('cancelled', 'not_performed')
        OR (bl.source_type = 'exam' AND bl.source_id LIKE 'exam-%-selected-%'
            AND NOT EXISTS (
                SELECT 1 FROM public.luot_phi_kham k
                 WHERE k.clinic_id = bl.clinic_id AND k.visit_id = bl.visit_id
                   AND k.bo_luc IS NULL
                   AND bl.source_id = 'exam-' || k.visit_id::text || '-selected-'
                                      || k.service_price_id::text)))
"""


async def bao_cao_tien_thua(
    conn: asyncpg.Connection,
    clinic_id: str,
    tu: Any,
    den: Any,
    co_so: str | None = None,
) -> dict[str, int]:
    """Tiền thừa của các lượt trong khoảng ngày (giờ VN) cho báo cáo cuối ngày
    (06/10/2026, E2c): đã hoàn · giữ lại · còn treo (chưa hoàn, chưa giữ lại)."""
    vids = [
        str(v)
        for v in await conn.fetchval(
            "SELECT coalesce(array_agg(visit_id::text), '{}') FROM public.visit"
            " WHERE clinic_id = $1::uuid AND (coalesce(checked_in_at, created_at)"
            "   AT TIME ZONE 'Asia/Ho_Chi_Minh')::date BETWEEN $2 AND $3"
            # Báo cáo lọc một cơ sở (08/10/2026): chỉ lượt của cơ sở ấy.
            "   AND coalesce(public.co_so_cua_luot(clinic_id, visit_id), $4::uuid)"
            "       IS NOT DISTINCT FROM"
            "       coalesce($4::uuid, public.co_so_cua_luot(clinic_id, visit_id))",
            clinic_id,
            tu,
            den,
            co_so,
        )
    ]
    if not vids:
        return {"da_hoan": 0, "giu_lai": 0, "con_treo": 0, "so_luot_con_treo": 0}
    dong = await dong_tien_thua(conn, clinic_id, vids)
    giu = await giu_lai_dang_co(conn, clinic_id, vids)
    giu_lai = con_treo = so_luot = 0
    for vid, ds in dong.items():
        tong = sum(int(d["so_tien"]) for d in ds)
        g = int(giu[vid]["so_tien"]) if vid in giu else 0
        giu_lai += min(g, tong)
        if tong > g:
            con_treo += tong - g
            so_luot += 1
    da_hoan = int(await conn.fetchval(_HOAN_TIEN_THUA_SQL, clinic_id, vids) or 0)
    return {
        "da_hoan": da_hoan,
        "giu_lai": giu_lai,
        "con_treo": con_treo,
        "so_luot_con_treo": so_luot,
    }


__all__ = [
    "bao_cao_tien_thua",
    "dong_tien_thua",
    "giu_lai_dang_co",
    "tien_thua_khi_ve",
    "tom_tat_khi_ve",
]
