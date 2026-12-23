"""Ví khả dụng của khách và luật "ví không âm" (kế hoạch tài chính 4.5, M8 — 3c).

Ví khả dụng = cộng ví mọi phần của khách: tiền dư ở các phần lượt / gói nơi nó sinh
ra, trừ phần ``vi`` (âm đúng số đã trả bằng ví). Tính TỪ SỰ VIỆC trong chính giao
dịch, không đọc sổ nghĩa vụ — sổ ghi sau khi giao dịch commit nên có thể chậm một
nhịp.

Lệnh tiêu ví (trả bằng ví, lập phiếu hoàn) ghi trước, rồi gọi ``chan_vi_am`` trong
cùng giao dịch: khoá theo khách (cùng khoá sổ nghĩa vụ) rồi mới tính. Hai lệnh cùng
khách chen nhau: lệnh sau đợi khoá tới khi lệnh trước commit, lúc tính đã thấy số
của lệnh trước (READ COMMITTED đọc ảnh mới mỗi câu) → ví âm thì lệnh sau bị huỷ cả
giao dịch.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import Any

import asyncpg

from clinicai.api.exceptions import ConflictError
from clinicai.api.identity import StaffIdentity
from clinicai.services.phan_thu import TRA_VI

# ``nghia_vu`` (→ gia_tri → bill_service → cashier_board → hoan_tien_service) nạp
# trong hàm: ``hoan_tien_service`` và ``payment_service`` gọi tệp này, nạp đầu tệp
# thì thành vòng.

#: Lượt của khách có dòng hoá đơn đã chụp — chỉ chúng giữ được tiền. Chỉ định mang
#: sang lượt sau thì tiền đi theo nó, còn dòng hoá đơn vẫn ghi ở lượt đã thu.
_LUOT_CO_TIEN_SQL = """
SELECT v.visit_id::text AS visit_id, v.clinic_patient_id::text AS khach
  FROM public.visit v
 WHERE v.clinic_id = $1::uuid AND v.clinic_patient_id = ANY($2::uuid[])
   AND (EXISTS (SELECT 1 FROM public.payment_bill_line bl
                 WHERE bl.clinic_id = v.clinic_id AND bl.visit_id = v.visit_id)
        OR EXISTS (SELECT 1 FROM public.service_order o
                     JOIN public.payment_bill_line bl
                       ON bl.clinic_id = o.clinic_id
                      AND bl.source_type = 'service_order'
                      AND bl.source_id = o.id::text
                    WHERE o.clinic_id = v.clinic_id AND o.visit_id = v.visit_id))
"""


async def vi_cac_khach(
    conn: asyncpg.Connection, clinic_id: str, khach_ids: Sequence[str | None]
) -> dict[str, int]:
    """Ví khả dụng hiện tại của nhiều khách — hàm DUY NHẤT trả lời "ví còn bao
    nhiêu": quầy hiện số này, lệnh thu kiểm cũng bằng số này. Đọc sổ để hiện thì
    chip Ví còn tiền vừa tiêu tới khi sổ ghi xong (bấm thật 23/12)."""
    from clinicai.services.tai_chinh.nghia_vu import (
        so_du_cac_goi,
        so_du_cac_luot,
        so_du_cac_vi,
    )

    ids = sorted({str(k) for k in khach_ids if k})
    if not ids:
        return {}
    chu = {
        str(r["visit_id"]): str(r["khach"])
        for r in await conn.fetch(_LUOT_CO_TIEN_SQL, clinic_id, ids)
    }
    phan_vi = await so_du_cac_vi(conn, clinic_id, ids)
    out = {k: phan_vi[k].vi for k in ids}
    cac_luot = await so_du_cac_luot(conn, clinic_id, list(chu)) if chu else {}
    for phan, sd in cac_luot.items():
        out[chu[phan.removeprefix("luot:")]] += sd.vi
    for khach, sd in (await so_du_cac_goi(conn, clinic_id, ids)).values():
        out[khach] += sd.vi
    return out


async def vi_kha_dung(conn: asyncpg.Connection, clinic_id: str, khach: str) -> int:
    """Ví khả dụng hiện tại của một khách (có thể âm nếu một lệnh vừa tiêu quá)."""
    return (await vi_cac_khach(conn, clinic_id, [khach]))[str(khach)]


async def chan_vi_am(
    conn: asyncpg.Connection, clinic_id: str, khach: str | None, *, dung: int = 0
) -> None:
    """Gọi SAU khi đã ghi lệnh tiêu ví, trong cùng giao dịch. Ví âm → 409, cả giao
    dịch huỷ. ``dung``: số vừa trả bằng ví (để câu báo nói còn bao nhiêu)."""
    from clinicai.services.cong_no_service import tien_vn
    from clinicai.services.tai_chinh.nghia_vu import khoa_khach

    if not khach:
        return
    await khoa_khach(conn, clinic_id, khach)
    con = await vi_kha_dung(conn, clinic_id, khach)
    if con >= 0:
        return
    if dung:
        con_truoc, can = tien_vn(con + dung), tien_vn(dung)
        raise ConflictError(f"Ví của khách không đủ: còn {con_truoc}đ, cần {can}đ.")
    raise ConflictError(
        f"Không làm được: ví của khách sẽ âm {tien_vn(-con)}đ — tiền này đã được"
        " dùng trả lượt khác. Tải lại để xem số mới."
    )


async def tra_bang_vi(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    khach: str | None,
    method: str | None,
    so_tien: int,
) -> None:
    """Một dòng gọi ở hai nhánh ghi lần thu (``payment_service``), sau khi đã ghi
    lần thu + dòng hoá đơn: lần thu ``VI`` thì kiểm ví đủ; hình thức khác bỏ qua."""
    if method == TRA_VI:
        await chan_vi_am(conn, identity.clinic_id, khach, dung=so_tien)


async def lam_roi_chan_vi(
    conn: asyncpg.Connection,
    clinic_id: str,
    lam: Callable[[asyncpg.Connection], Awaitable[tuple[dict[str, Any], str]]],
) -> tuple[dict[str, Any], str]:
    """Chạy một lệnh liệu trình rồi kiểm ví khách của liệu trình ấy (mở lại, hoàn
    tác, sửa giá… kéo tiền từ ví về gói). Gọi trong giao dịch của lệnh."""
    kq, dich = await lam(conn)
    khach = await conn.fetchval(
        "SELECT clinic_patient_id::text FROM public.lieu_trinh"
        " WHERE clinic_id = $1::uuid AND id::text = $2",
        clinic_id,
        str(dich),
    )
    await chan_vi_am(conn, clinic_id, khach)
    return kq, dich


__all__ = [
    "chan_vi_am",
    "lam_roi_chan_vi",
    "tra_bang_vi",
    "vi_cac_khach",
    "vi_kha_dung",
]
