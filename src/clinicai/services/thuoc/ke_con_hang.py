"""Kê đơn chỉ được thuốc CÓ trong danh mục; QUẦY chỉ thêm được thuốc ĐANG có hàng.

Luật 24/09 "thuốc gõ tay thì tự thêm vào danh mục (needs_review)" là SAI, bỏ hẳn:
dòng không có mã thuốc và không khớp tên thuốc có sẵn → 422.

Bàn khám / sửa đơn KÊ ĐƯỢC thuốc đang hết (Tuyền 03/12/2026, gỡ luật 30/11 ở bàn
khám — `docs/KE-HOACH-DON-THUOC-LIEU-NGAY.md` việc 1): bác sĩ kê đúng chuyên môn, ô
chọn ghi "Hết ở cả kho và quầy"; quầy thu không thu dòng ấy (`hoa_don_thuoc`).
Nhưng chỉ thuốc ĐÃ CÓ LÔ ở kho / quầy của cơ sở (lô về 0 vẫn tính) — thuốc chỉ nằm
trong danh mục, chưa từng nhập, thì không kê được (Tuyền 03/12: "thuốc ở bàn khám là
thuốc ở kho và quầy, không phải lấy list ở danh mục").
Quầy "lấy thêm thuốc" (`chan_ke_dong_quay`) vẫn chặn thuốc hết (số còn bán được =
`thuoc.het_hang.con_ban_duoc`) → 422 kèm tên thuốc.

Vật tư MIỄN (tồn âm được phép, Quang chốt).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import asyncpg

from clinicai.api.exceptions import ValidationError
from clinicai.services.don_vi_thuoc import BangDonVi, QuyDoiDong, doc_bang
from clinicai.services.thuoc.het_hang import (
    TonThuoc,
    con_ban_duoc,
    doc_hang_ban_duoc,
    ly_do_thieu,
)
from clinicai.services.vat_tu_trung_ma import thuoc_la_vat_tu

HET_KHI_KE = "đang hết ở quầy và kho"


async def tim_thuoc_danh_muc(
    conn: asyncpg.Connection, clinic_id: str, ten: str | None
) -> str:
    """Mã thuốc theo TÊN trùng khít (bỏ hoa/thường và mọi dấu cách — "Dunium/
    Fetogard" khớp "Dunium/ Fetogard"). Không có → 422, KHÔNG tự thêm danh mục."""
    chu = " ".join((ten or "").split())
    co = (
        await conn.fetchval(
            "SELECT id::text FROM public.drug_catalog WHERE clinic_id = $1::uuid"
            " AND is_active"
            " AND (regexp_replace(lower(name_raw), '\\s', '', 'g')"
            "      = regexp_replace(lower($2), '\\s', '', 'g')"
            "   OR regexp_replace(lower(name_base), '\\s', '', 'g')"
            "      = regexp_replace(lower($2), '\\s', '', 'g'))"
            " ORDER BY created_at, id LIMIT 1",
            clinic_id,
            chu,
        )
        if chu
        else None
    )
    if co is None:
        raise ValidationError(
            f"“{chu or 'Dòng thuốc trống'}” không có trong danh mục thuốc — chọn "
            "thuốc từ danh sách (chỉ thuốc đang có ở quầy / kho)."
        )
    return str(co)


async def chan_ke_het_hang(
    conn: asyncpg.Connection,
    clinic_id: str,
    *,
    visit_id: Any,
    thuoc: str,
    quantity: str | None,
    ten: str | None = None,
) -> None:
    """422 nếu thuốc `thuoc` (theo đơn vị ghi trong `quantity`, "2 hộp") đang hết
    ở quầy + kho của cơ sở lượt. Gọi cho dòng MỚI / dòng ĐỔI thuốc."""
    if await thuoc_la_vat_tu(conn, clinic_id, [thuoc]):
        return
    r = await conn.fetchrow(
        "SELECT public.co_so_cua_luot($1::uuid, $2::uuid)::text AS co_so,"
        "       public.don_vi_tu_van_ban($3) AS dv,"
        "       (SELECT coalesce(name_base, name_raw) FROM public.drug_catalog"
        "         WHERE id = $4::uuid AND clinic_id = $1::uuid) AS ten",
        clinic_id,
        str(visit_id),
        quantity,
        thuoc,
    )
    if r["ten"] is None:  # mã của phòng khám khác / không tồn tại: nói đúng lỗi
        raise ValidationError("Thuốc đã chọn không thuộc danh mục của phòng khám này.")
    b = (await doc_bang(conn, clinic_id, [thuoc])).get(thuoc, BangDonVi())
    dv = b.don_vi_dong(r["dv"]) or b.goc  # trống = mẹ, chưa khai mẹ thì gốc
    doi = QuyDoiDong(don_vi=dv, he_so_dong=b.he_so(dv), bang=b)
    ton = (await doc_hang_ban_duoc(conn, clinic_id, [(r["co_so"], thuoc)])).get(
        (str(r["co_so"]), thuoc), TonThuoc()
    )
    con = con_ban_duoc(ton, doi)
    if con <= 0:
        raise ValidationError(
            f"“{r['ten'] or ten or 'Thuốc này'}”: "
            f"{ly_do_thieu(ton, doi, con, het=HET_KHI_KE)} — không kê được. Chọn "
            "thuốc khác, hoặc nhờ kho nhập lô / chuyển kho → quầy."
        )


async def thuoc_da_co_lo(
    conn: asyncpg.Connection, clinic_id: str, visit_id: Any, thuoc_ids: Iterable[Any]
) -> set[str]:
    """Những mã trong `thuoc_ids` KÊ ĐƯỢC ở cơ sở của lượt: đã từng có lô ở kho /
    quầy cơ sở (lô về 0 vẫn tính là có), hoặc là vật tư (MIỄN). Cơ sở lượt không rõ
    → mọi mã (không đoán). MỘT câu trả lời cho lúc lưu (`chan_ke_chua_co_lo`) và mẫu
    đơn gợi ý (`mau_don_goi_y`); cùng câu hỏi với cờ `co_o_kho_quay` của ô chọn."""
    ds = sorted({str(t) for t in thuoc_ids if t})
    if not ds:
        return set()
    rows = await conn.fetch(
        "SELECT d::text AS id FROM unnest($3::uuid[]) AS d"
        " WHERE public.co_so_cua_luot($1::uuid, $2::uuid) IS NULL"
        "    OR EXISTS (SELECT 1 FROM public.drug_batch b"
        "     WHERE b.clinic_id = $1::uuid AND b.drug_catalog_id = d"
        "       AND b.location_id = public.co_so_cua_luot($1::uuid, $2::uuid))",
        clinic_id,
        str(visit_id),
        ds,
    )
    return {r["id"] for r in rows} | await thuoc_la_vat_tu(conn, clinic_id, ds)


async def chan_ke_chua_co_lo(
    conn: asyncpg.Connection, clinic_id: str, *, visit_id: Any, thuoc: str
) -> None:
    """422 nếu thuốc `thuoc` không thuộc danh mục, hoặc không kê được ở cơ sở lượt
    (`thuoc_da_co_lo`)."""
    if await thuoc_la_vat_tu(conn, clinic_id, [thuoc]):
        return
    ten = await conn.fetchval(
        "SELECT coalesce(name_base, name_raw) FROM public.drug_catalog"
        " WHERE id = $2::uuid AND clinic_id = $1::uuid",
        clinic_id,
        thuoc,
    )
    if ten is None:
        raise ValidationError("Thuốc đã chọn không thuộc danh mục của phòng khám này.")
    if str(thuoc) not in await thuoc_da_co_lo(conn, clinic_id, visit_id, [thuoc]):
        raise ValidationError(
            f"“{ten}” chưa có ở kho / quầy của cơ sở (chưa nhập lô nào) — không "
            "kê được. Chọn thuốc khác, hoặc nhờ kho nhập thuốc trước."
        )


def _chu_dong(v: Any) -> str | None:
    s = str(v or "").strip()
    return s or None


def _cung_ten(cu: Any, moi: dict[str, Any]) -> bool:
    def t(x: Any) -> str:
        return " ".join(str(x or "").split()).casefold()

    return t(cu.get("drug_name_raw")) == t(moi.get("drug_name"))


async def ma_thuoc_dong(
    conn: asyncpg.Connection,
    *,
    clinic_id: str | None,
    item: dict[str, Any],
    visit_id: Any,
    cu: Any = None,
) -> str | None:
    """Mã thuốc KHO của một dòng đơn bác sĩ lưu (`dinh_chinh_don`). Màn gửi mã thì
    dùng mã; không thì tìm theo TÊN; không có → 422. Thuốc đang hết vẫn kê được
    (03/12); dòng mới / ĐỔI thuốc mà thuốc chưa từng có lô ở cơ sở → 422. Dòng cũ
    GIỮ thuốc (cùng mã, hoặc không gửi mã mà cùng tên đã kê — kể cả dòng gõ tay
    trước 30/11, mã rỗng) thì không xét."""
    if clinic_id is None:  # bài kiểm SQL trên bảng tạm, không có danh mục thật
        return _chu_dong(item.get("drug_catalog_id"))
    thuoc_cu = _chu_dong(cu.get("drug_catalog_id")) if cu else None
    if cu and not _chu_dong(item.get("drug_catalog_id")) and _cung_ten(cu, item):
        return thuoc_cu
    ma = _chu_dong(item.get("drug_catalog_id")) or await tim_thuoc_danh_muc(
        conn, clinic_id, _chu_dong(item.get("drug_name"))
    )
    if ma != thuoc_cu:
        await chan_ke_chua_co_lo(conn, clinic_id, visit_id=visit_id, thuoc=ma)
    return ma


async def chan_ke_dong_quay(
    conn: asyncpg.Connection,
    clinic_id: str,
    visit_id: Any,
    *,
    pid: str | None,
    thuoc: str,
    quantity: str | None,
) -> None:
    """Quầy "lấy thêm thuốc": dòng mới (`pid` rỗng) hoặc dòng đổi sang thuốc khác
    phải đang có hàng. Dòng giữ nguyên thuốc thì không xét."""
    cu = (
        await conn.fetchval(
            "SELECT drug_catalog_id::text FROM public.prescription"
            " WHERE id = $1::uuid AND clinic_id = $2::uuid AND removed_at IS NULL",
            pid,
            clinic_id,
        )
        if pid
        else None
    )
    if cu != thuoc:
        await chan_ke_het_hang(
            conn, clinic_id, visit_id=visit_id, thuoc=thuoc, quantity=quantity
        )


__all__ = [
    "HET_KHI_KE",
    "chan_ke_chua_co_lo",
    "chan_ke_dong_quay",
    "chan_ke_het_hang",
    "ma_thuoc_dong",
    "thuoc_da_co_lo",
    "tim_thuoc_danh_muc",
]
