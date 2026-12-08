"""Ô chọn thuốc ở màn kê đơn (Bàn khám, Bàn tư vấn, quầy bán lẻ) — kế hoạch mục 13.

Máy chủ trả sẵn cho mỗi thuốc kho tồn của cơ sở theo đơn vị gốc ("còn 3 hộp" /
"hết hàng"); thuốc còn hàng xếp trước. Tồn lấy từ `danh_muc` của Kho thuốc +
`BangDonVi.ton_goc` — không đếm tồn lần thứ hai.

BÀN KHÁM KÊ ĐƯỢC THUỐC HẾT HÀNG (Tuyền 03/12/2026, bỏ luật 30/11 ở bàn khám): ô chọn
hiện thuốc ĐÃ CÓ LÔ ở kho / quầy cơ sở (`co_o_kho_quay`, lô về 0 vẫn hiện) — không
phải cả danh mục; thuốc hết ở CẢ kho lẫn quầy mang cờ `het_ca_kho_quay` để
màn ghi cảnh báo cạnh tên. Cờ tính bằng ĐÚNG hàm của quầy thu
(`het_hang.con_o_kho_quay`), không đếm lần thứ hai. Quầy chỉ bán lô ĐANG Ở QUẦY
(Tuyền 08/12) — bàn khám vẫn tính cả kho, không đổi.

Không hiện "kho còn — chuyển ra quầy" ở bàn khám (Tuyền 26/11): việc chuyển là
của người kho, ở màn Kho thuốc.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.services.don_vi_thuoc import BangDonVi, QuyDoiDong, doc_bang, so_dep
from clinicai.services.pharmacy_service import PharmacyService
from clinicai.services.thuoc.cach_dung_db import don_vi_lieu, gan_mac_dinh_ke_don
from clinicai.services.thuoc.het_hang import (
    TonThuoc,
    con_o_kho_quay,
    doc_hang_ban_duoc,
)
from clinicai.services.thuoc.me_con import chu_me_con
from clinicai.services.vat_tu_trung_ma import thuoc_la_vat_tu


def het_ca_kho_quay(ton: TonThuoc, bang: BangDonVi) -> bool:
    """Không còn gì bán được ở quầy lẫn kho của cơ sở. Thuần.

    Có lô mà không đổi được về đơn vị kê (thiếu hệ số) thì KHÔNG nói là hết —
    không đoán; quầy sẽ nói đúng việc phải làm (`het_hang.ly_do_thieu`)."""
    dv = bang.don_vi_ke
    doi = QuyDoiDong(don_vi=dv, he_so_dong=bang.he_so(dv), bang=bang)
    if any(doi.ty_le(b.unit) is None for b in ton.lo):
        return False
    return con_o_kho_quay(ton, doi) <= 0


async def thuoc_het_hang(
    conn: asyncpg.Connection,
    clinic_id: str,
    co_so: str | None,
    thuoc_ids: Iterable[str | None],
) -> set[str]:
    """Mã những thuốc đang hết ở cả quầy lẫn kho của cơ sở `co_so`. Vật tư trùng
    mã MIỄN (tồn âm được phép, Quang chốt). Cơ sở không rõ → không nói thuốc nào hết."""
    ds = sorted({str(t) for t in thuoc_ids if t})
    if not ds or not co_so:
        return set()
    vat_tu = await thuoc_la_vat_tu(conn, clinic_id, ds)
    ds = [t for t in ds if t not in vat_tu]
    ton = await doc_hang_ban_duoc(conn, clinic_id, [(co_so, t) for t in ds])
    bang = await doc_bang(conn, clinic_id, ds)
    return {
        t
        for t in ds
        if het_ca_kho_quay(
            ton.get((str(co_so), t), TonThuoc()), bang.get(t, BangDonVi())
        )
    }


async def thuoc_het_cua_luot(
    conn: asyncpg.Connection,
    clinic_id: str,
    visit_id: str,
    dong: Iterable[Mapping[str, Any]],
) -> set[str]:
    """`thuoc_het_hang` ở cơ sở của LƯỢT (`co_so_cua_luot`) cho các dòng có
    `drug_catalog_id` — "Bán theo đơn này" bỏ qua thuốc hết thay vì nổ cả lần nối."""
    co_so = await conn.fetchval(
        "SELECT public.co_so_cua_luot($1::uuid, $2::uuid)::text", clinic_id, visit_id
    )
    return await thuoc_het_hang(
        conn, clinic_id, co_so, [d.get("drug_catalog_id") for d in dong]
    )


def chu_ton_ke_don(bang: BangDonVi, ton_theo_don_vi: list[dict[str, Any]]) -> str:
    """Chữ “còn 3 hộp” theo đơn vị gốc; chưa khai đơn vị thì đọc từng đơn vị lô."""
    if bang.co_goc:
        tong = bang.ton_goc(ton_theo_don_vi)
        tong = tong.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        if tong <= 0:
            return "hết hàng"
        # Có khai mẹ (hộp = N viên): "còn 303 hộp + 50 viên" (Tuyền 26/11).
        return f"còn {chu_me_con(bang, tong) or f'{so_dep(tong)} {bang.goc}'}"
    phan = [
        f"{so_dep(Decimal(str(x.get('ton') or 0)))} {x.get('don_vi') or ''}".strip()
        for x in ton_theo_don_vi
        if Decimal(str(x.get("ton") or 0)) > 0
    ]
    return "còn " + " · ".join(phan) if phan else "hết hàng"


def chu_quy_cach(r: dict[str, Any]) -> str | None:
    """Khối đơn vị con của Danh mục → "60 viên" (màn ghi "hộp (60 viên)" ở cột ĐVT);
    chưa khai / 1 con → None (Tuyền 26/11: đơn vị thống nhất là "hộp", hiện kèm số
    viên cho người kê biết)."""
    so, con = r.get("so_con"), r.get("don_vi_con")
    if not (so and con) or Decimal(str(so)) <= 1:
        return None
    return f"{so_dep(Decimal(str(so)))} {con}"


def sap_xep_ke_don(
    mau: list[dict[str, Any]],
    ton: dict[str, list[dict[str, Any]]],
    bang: dict[str, BangDonVi],
) -> list[dict[str, Any]]:
    """Hàm thuần: gắn tồn cho thuốc kho, xếp thuốc còn hàng lên trước.

    Nhãn phiếu chưa gắn thuốc kho giữ nguyên (không tồn, `con_hang` False). Trong
    cùng nhóm giữ thứ tự cũ (phiếu trước, danh mục sau) — sort ổn định."""
    ra: list[dict[str, Any]] = []
    for m in mau:
        ma = m.get("drug_catalog_id")
        if not ma:
            ra.append({**m, "ton_chu": None, "con_hang": False})
            continue
        chu = chu_ton_ke_don(bang.get(str(ma), BangDonVi()), ton.get(str(ma), []))
        ra.append({**m, "ton_chu": chu, "con_hang": chu != "hết hàng"})
    ra.sort(key=lambda x: not x["con_hang"])
    return ra


async def gan_ton_ke_don(
    pool: asyncpg.Pool,
    identity: StaffIdentity,
    mau: list[dict[str, Any]],
    bang: dict[str, BangDonVi],
) -> list[dict[str, Any]]:
    """Một dòng gọi từ `phieu_kham_service.tham_chieu_that`."""
    dm = await PharmacyService(pool).danh_muc(identity=identity)
    ton = {str(r["id"]): list(r.get("ton_theo_don_vi") or []) for r in dm}
    ten = {str(r["id"]): str(r["ten"]) for r in dm}
    # Có lô ở kho / quầy cơ sở (kể cả lô về 0): `don_vi_lo` rơi về mọi lô khi không
    # lô nào còn tồn. Cùng câu hỏi máy chủ chặn lúc lưu (`chan_ke_chua_co_lo`).
    co_lo = {str(r["id"]) for r in dm if r.get("don_vi_lo")}
    async with pool.acquire() as conn:  # cách dùng mặc định có cấu trúc (PR E)
        await gan_mac_dinh_ke_don(conn, identity.clinic_id, mau)
        con = {
            str(r["id"]): dict(r)
            for r in await conn.fetch(
                "SELECT id::text, don_vi_con, so_lieu_moi_don_vi_goc AS so_con"
                " FROM public.drug_catalog"
                " WHERE clinic_id = $1::uuid AND don_vi_con IS NOT NULL",
                identity.clinic_id,
            )
        }
        het = await thuoc_het_hang(
            conn,
            identity.clinic_id,
            identity.location_id,
            [m.get("drug_catalog_id") for m in mau],
        )
    ra = sap_xep_ke_don(mau, ton, bang)
    for m in ra:
        # Tên như ở Kho thuốc (Tuyền 26/11: nhãn phiếu "Canxi" cho Ecanix D3 làm
        # người tìm "ecanix" không thấy, tưởng kho lỗi). Nhãn phiếu vẫn tìm được.
        ma = str(m.get("drug_catalog_id") or "")
        m["ten_kho"] = ten.get(ma)
        c = con.get(ma, {})
        m["quy_cach"] = chu_quy_cach(c) if c else None
        # Ô "Liều dùng" ghi theo đơn vị nào (viên / hộp) — cùng hàm đường lưu dùng.
        m["don_vi_lieu"] = (
            don_vi_lieu(bang[ma], c.get("don_vi_con"), c.get("so_con")).lieu
            if ma in bang
            else None
        )
        m["het_ca_kho_quay"] = ma in het
        m["co_o_kho_quay"] = ma in co_lo
    return ra


__all__ = [
    "chu_quy_cach",
    "chu_ton_ke_don",
    "gan_ton_ke_don",
    "het_ca_kho_quay",
    "sap_xep_ke_don",
    "thuoc_het_cua_luot",
    "thuoc_het_hang",
]
