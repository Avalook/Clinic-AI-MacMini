"""Bản sửa (đính chính) phiếu kiểm ca — giữ TỪNG LÔ như phiếu gốc (Tuyền 03/12/2026).

Bản đầu của đếm theo lô (02/12) để bản sửa chỉ chép tổng theo thuốc: màn mất lô /
hạn, số đã nhập không khớp dòng gửi → "Chưa đếm thuốc nào", và nếu chốt được thì
lệch chia theo luật cũ (trừ lô gần hạn) — sai lô. Nay bản sửa chép mọi lô của phiếu
gốc, chỉ sửa được đúng các lô ấy, và lệch tính so với sổ TỪNG LÔ mà phiếu gốc chụp
lúc chốt (bản sửa đính chính số đếm cũ, không so với tồn hiện tại).

Phiếu gốc chốt trước khi có lô (không có `kiem_ke_ca_dong_lo`) → bản sửa vẫn theo
thuốc như trước.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from typing import Any

import asyncpg

from clinicai.api.exceptions import ValidationError


async def chep_lo_ban_sua(conn: asyncpg.Connection, goc: str, moi: str) -> None:
    """Chép số từng lô của phiếu gốc sang bản sửa (sau khi đã chép dòng thuốc)."""
    await conn.execute(
        "INSERT INTO public.kiem_ke_ca_dong_lo (clinic_id, kiem_ke_ca_id,"
        " drug_catalog_id, don_vi, drug_batch_id, dem, dem_luc)"
        " SELECT clinic_id, $2::uuid, drug_catalog_id, don_vi, drug_batch_id, dem,"
        " dem_luc FROM public.kiem_ke_ca_dong_lo WHERE kiem_ke_ca_id = $1::uuid",
        goc,
        moi,
    )


async def kiem_ghi_ban_sua(
    conn: asyncpg.Connection,
    goc: str,
    ghi: Sequence[tuple[Any, ...]],
    ghi_lo: Sequence[tuple[Any, ...]],
) -> None:
    """Bản sửa chỉ sửa đúng các dòng phiếu trước đã đếm, không bỏ dòng nào, và thuốc
    phiếu trước đếm theo lô thì phải sửa theo lô — ghi theo thuốc sẽ xoá lô rồi chia
    lệch theo luật gần hạn (đúng lỗi 03/12)."""
    co_lo = {
        (r["thuoc"], r["don_vi"])
        for r in await conn.fetch(
            "SELECT DISTINCT drug_catalog_id::text AS thuoc, don_vi"
            " FROM public.kiem_ke_ca_dong_lo WHERE kiem_ke_ca_id = $1::uuid",
            goc,
        )
    }
    for i, thuoc, dv, so, *_ in [*ghi, *ghi_lo]:
        if not await conn.fetchval(
            "SELECT 1 FROM public.kiem_ke_ca_dong WHERE kiem_ke_ca_id=$1::uuid"
            " AND drug_catalog_id=$2::uuid AND don_vi=$3",
            goc,
            thuoc,
            dv,
        ):
            raise ValidationError(
                "Phiếu sửa chỉ sửa thuốc đã đếm; kiểm thuốc khác bằng phiếu mới."
            )
        if so is None:
            raise ValidationError("Bản sửa phải giữ các dòng đã đếm; nhập lại số đúng.")
    for i, thuoc, dv, *_ in ghi:
        if (thuoc, dv) in co_lo:
            raise ValidationError(f"Dòng {i}: thuốc này đếm theo lô — sửa số từng lô.")
    await _kiem_lo_ban_sua(conn, goc, ghi_lo)


async def _kiem_lo_ban_sua(
    conn: asyncpg.Connection, goc: str, ghi: Sequence[tuple[Any, ...]]
) -> None:
    """Bản sửa chỉ sửa lô phiếu gốc đã đếm; lô khác → kiểm bằng phiếu mới."""
    for i, thuoc, dv, _so, _gio, lo in ghi:
        if not await conn.fetchval(
            "SELECT 1 FROM public.kiem_ke_ca_dong_lo WHERE kiem_ke_ca_id = $1::uuid"
            " AND drug_batch_id = $2::uuid AND drug_catalog_id = $3::uuid"
            " AND don_vi = $4",
            goc,
            lo,
            thuoc,
            dv,
        ):
            raise ValidationError(
                f"Dòng {i}: bản sửa chỉ sửa lô của phiếu gốc; lô khác kiểm bằng"
                " phiếu mới."
            )


async def lech_ban_sua(
    conn: asyncpg.Connection, p: Any, dong: Sequence[Any]
) -> list[dict[str, Any]]:
    """Lệch của bản sửa = số đếm mới − sổ phiếu gốc đã chụp lúc chốt (tổng và từng
    lô). Cùng khuôn kết quả với `_tinh_lech` để `chot` / `xem_lech` dùng chung.
    Khác `ghep_lech_lo` ở câu hỏi: ở đây sổ = sổ phiếu trước đã chụp, ở đó sổ = tồn
    hiện tại lùi về mốc đếm."""
    goc = p["phieu_truoc_id"]
    cu = {
        (r["thuoc"], r["don_vi"]): r
        for r in await conn.fetch(
            "SELECT drug_catalog_id::text AS thuoc, don_vi, ton_may,"
            " giao_da_tach FROM public.kiem_ke_ca_dong WHERE kiem_ke_ca_id=$1::uuid",
            goc,
        )
    }
    lo_goc = {
        r["lo_id"]: Decimal(str(r["ton_may"] or 0))
        for r in await conn.fetch(
            "SELECT drug_batch_id::text AS lo_id, ton_may"
            " FROM public.kiem_ke_ca_dong_lo WHERE kiem_ke_ca_id = $1::uuid",
            goc,
        )
    }
    lo_moi: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in await conn.fetch(
        "SELECT l.drug_catalog_id::text AS thuoc, l.don_vi,"
        " l.drug_batch_id::text AS lo_id, b.batch_code, l.dem"
        " FROM public.kiem_ke_ca_dong_lo l JOIN public.drug_batch b"
        " ON b.id = l.drug_batch_id WHERE l.kiem_ke_ca_id = $1::uuid"
        " ORDER BY b.expiry_date NULLS LAST, b.batch_code",
        p["id"],
    ):
        ton = lo_goc.get(r["lo_id"], Decimal(0))
        dem = Decimal(str(r["dem"]))
        lo_moi.setdefault((r["thuoc"], r["don_vi"]), []).append(
            {
                "drug_batch_id": r["lo_id"],
                "batch_code": r["batch_code"],
                "dem": dem,
                "ton_may": ton,
                "lech": dem - ton,
            }
        )
    ra: list[dict[str, Any]] = []
    for r in dong:
        k = (r["thuoc"], r["don_vi"])
        g = cu.get(k)
        may = Decimal(str(g["ton_may"] if g else 0))
        n = Decimal(str(g["giao_da_tach"] if g and g["giao_da_tach"] else 0))
        x: dict[str, Any] = {
            "thuoc": r["thuoc"],
            "don_vi": r["don_vi"],
            "dem": r["dem"],
            "ton_may": may,
            "n": n,
            "moc": None,
            "lech": r["dem"] + n - may,
        }
        if k in lo_moi:
            x["lo"] = lo_moi[k]
        ra.append(x)
    return ra
