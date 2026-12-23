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
    và ví). "Giữ lại" (bảng `tien_thua_giu_lai`) đã bỏ: bảng chỉ còn lịch sử,
    Postgres cấm ghi; báo cáo đọc ví ở sổ nghĩa vụ (chặng 4).

Luật ở đây; TSX chỉ vẽ hộp và gửi lệnh.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any
from uuid import UUID

import asyncpg

from clinicai.services.phan_thu import chuan_hinh_thuc
from clinicai.services.tai_chinh.doc.nghia_vu import vi_theo_luot
from clinicai.services.tai_chinh.ghi.hoan_phieu_cu import la_phieu_cu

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
    UNION ALL
    -- (4) tiền khách trả dư gửi vào ví ở lần thu của lượt
    SELECT bl.id, NULL, NULL, NULL, NULL, NULL
      FROM public.payment_bill_line bl
     WHERE bl.clinic_id = $1::uuid AND bl.source_type = 'nap_vi'
       AND bl.visit_id = ANY($2::uuid[])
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
       AND bl.source_type IN ('service_order', 'phu_thu', 'exam', 'nap_vi')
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


#: ``payment_cycle.bill_revision`` của lần thu máy tự lập để bù nợ cùng lượt
#: (``tai_chinh/ghi/bu_no.py``).
DAU_BU_NO = "bu-no-cung-luot"


async def da_bu_cua_cac_luot(
    conn: asyncpg.Connection, clinic_id: str, visit_ids: list[str]
) -> dict[str, int]:
    """Lượt → tiền thừa của nó đã dùng để bù nợ cùng lượt (còn hiệu lực)."""
    rows = await conn.fetch(
        "SELECT visit_id::text AS v, sum(amount) AS so FROM public.payment_cycle"
        " WHERE clinic_id = $1::uuid AND visit_id = ANY($2::uuid[])"
        "   AND status = 'PAID' AND method = 'VI' AND bill_revision = $3"
        " GROUP BY visit_id",
        clinic_id,
        _uuid_chuan(visit_ids),
        DAU_BU_NO,
    )
    return {r["v"]: int(r["so"]) for r in rows}


def tru_da_bu(dong: list[dict[str, Any]], da_bu: int) -> list[dict[str, Any]]:
    """Bớt phần đã bù nợ khỏi các dòng tiền thừa. Thuần. Lấy ở tiền khách gửi ví
    trước, rồi dòng trả bằng ví, rồi mới tới dòng tiền thật — để phần còn hoàn được
    vẫn theo đúng hình thức khách đã đưa."""
    ra = [dict(d) for d in dong]
    con = da_bu
    for d in sorted(
        ra, key=lambda d: (d["loai"] != "GUI_VI", d.get("hinh_thuc") != "VI")
    ):
        cat = min(con, int(d["so_tien"]))
        if cat <= 0:
            continue
        con -= cat
        d["so_tien"] = int(d["so_tien"]) - cat
        if "sl_moi_dong" in d:
            d["con_sl"] = (d["so_tien"] * d["sl_moi_dong"]).quantize(Decimal("1e-12"))
    return [d for d in ra if d["so_tien"] > 0]


async def _gan_phieu_cu(
    conn: asyncpg.Connection, clinic_id: str, dong: list[dict[str, Any]]
) -> None:
    """Mỗi dòng thêm ``phieu_cu``: phiếu thu gốc của ngày trước hôm nay."""
    rows = await conn.fetch(
        "SELECT payment_cycle_id::text AS id, paid_at FROM public.payment_cycle"
        " WHERE clinic_id = $1::uuid AND payment_cycle_id = ANY($2::uuid[])",
        clinic_id,
        list({d["payment_cycle_id"] for d in dong}),
    )
    cu = {r["id"] for r in rows if la_phieu_cu(r["paid_at"])}
    for d in dong:
        d["phieu_cu"] = d["payment_cycle_id"] in cu


async def dong_tien_thua(
    conn: asyncpg.Connection,
    clinic_id: str,
    visit_ids: list[str],
    *,
    tru_bu: bool = True,
) -> dict[str, list[dict[str, Any]]]:
    """Lượt → các DÒNG HOÁ ĐƠN còn tiền thừa (đủ để hoàn đúng từng dòng), đã trừ
    phần bù nợ cùng lượt (``tru_bu=False``: chưa trừ)."""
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
                # Số lượng ứng với một đồng — để hoàn một phần dòng.
                "sl_moi_dong": Decimal(str(d["quantity"])) / int(d["line_total"]),
                "loai": (
                    "BO_DICH_VU_KHAM"
                    if d["source_type"] == "exam"
                    else "GUI_VI"
                    if d["source_type"] == "nap_vi"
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
    if not out:
        return {}
    await _gan_phieu_cu(conn, clinic_id, [d for ds in out.values() for d in ds])
    if not tru_bu:
        return dict(out)
    da_bu = await da_bu_cua_cac_luot(conn, clinic_id, list(out))
    con = {v: tru_da_bu(ds, da_bu.get(v, 0)) for v, ds in out.items()}
    return {v: ds for v, ds in con.items() if ds}


def gom_theo_hinh_thuc(dong: list[dict[str, Any]]) -> dict[str, int]:
    """Hoàn mặc định theo hình thức khách đã trả (G4d, R6): nút ghi rõ "hoàn X tiền
    mặt · Y chuyển khoản" trước khi bấm. Món trả bằng ví thì hoàn tiền mặt, đúng như
    ``hoan_tien_thua``. Hàm thuần."""
    out: dict[str, int] = {}
    for d in dong:
        ht = chuan_hinh_thuc(d.get("hinh_thuc")) or "CASH"
        out[ht] = out.get(ht, 0) + int(d["so_tien"])
    return out


def tom_tat_khi_ve(dong: list[dict[str, Any]]) -> dict[str, Any]:
    """Hộp tiền thừa lúc check-out (chỉ báo, không chặn). Hàm thuần."""
    return {
        "tong": sum(int(d["so_tien"]) for d in dong),
        "phieu_cu": any(d.get("phieu_cu") for d in dong),
        "theo_hinh_thuc": gom_theo_hinh_thuc(dong),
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
    from clinicai.services.tai_chinh.doc.hoan_duoc import dong_hoan_duoc

    dong, dang_thua = await dong_hoan_duoc(conn, clinic_id, visit_id)
    return {**tom_tat_khi_ve(dong), "dang_thua": dang_thua}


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
        OR bl.source_type = 'nap_vi'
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
    """Tiền thừa của các lượt trong khoảng ngày (giờ VN) cho báo cáo cuối ngày:
    đã hoàn · còn trong ví khách (sổ nghĩa vụ — không còn "giữ lại", 3d)."""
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
        return {"da_hoan": 0, "trong_vi": 0, "so_luot_trong_vi": 0}
    vi = await vi_theo_luot(conn, clinic_id, vids)
    da_hoan = int(await conn.fetchval(_HOAN_TIEN_THUA_SQL, clinic_id, vids) or 0)
    return {
        "da_hoan": da_hoan,
        "trong_vi": sum(vi.values()),
        "so_luot_trong_vi": len(vi),
    }


__all__ = [
    "bao_cao_tien_thua",
    "dong_tien_thua",
    "tien_thua_khi_ve",
    "tom_tat_khi_ve",
]
