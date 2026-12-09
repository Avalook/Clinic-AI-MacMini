"""Kiểm đầu / cuối ca ĐẾM THEO LÔ (Tuyền duyệt 02/12/2026).

Mỗi lô quầy một số đếm (`kiem_ke_ca_dong_lo`); dòng thuốc (`kiem_ke_ca_dong`) giữ
TỔNG = cộng các lô (trigger cuối giao dịch ép), nên mọi chỗ đọc tổng — báo cáo,
chuông lệch, xuất-nhập-tồn theo ca — không đổi. Khác duy nhất ở lúc chốt: lệch của
từng lô ghi `ADJUST` thẳng vào lô đó, thay cho cách chia cũ (thừa → lô nhập gần nhất,
thiếu → lô gần hết hạn) — cách chia cũ chỉ còn cho phiếu không có dòng lô (phiếu cũ và
bản sửa của nó; bản sửa phiếu có lô: `kiem_ca_ban_sua`) và phần "đã giao chưa gắn
lô" không thuộc lô nào.

Sổ của một lô "tại lúc đếm" = tồn hiện tại − mọi dòng sổ vật lý của lô ấy SAU lúc gõ
số của CHÍNH lô đó (không tính ADJUST — đó là sửa sổ). Mỗi lô một mốc: đếm lô A lúc
16:00, bán từ A lúc 16:30, đếm lô B lúc 17:00 thì A không bị tính thừa.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

import asyncpg

from clinicai.api.exceptions import ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.services.kiem_ke_ap_lech import KHONG_DU_TON, ap_lech_chia, ghi_adjust

LO_ROI_QUAY = "Lô đã chuyển khỏi quầy — chỉnh tồn lô này ở Kho, không theo phiếu ca."

#: (stt dòng gửi lên, thuốc, đơn vị, số đếm | None = bỏ, giờ gõ, lô)
DongLo = tuple[int, str, str, Decimal | None, datetime | None, str]


# ── Lưu số đếm theo lô ───────────────────────────────────────────────────


async def luu_lo(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    co_so: str,
    p: Any,
    ghi: Sequence[DongLo],
    bay_gio: datetime,
) -> None:
    """Ghi số đếm từng lô (trong giao dịch + khoá phiếu của `luu_dem`), rồi đặt
    tổng của dòng thuốc = cộng các lô. Lô bị xoá hết số → bỏ cả dòng thuốc."""
    if not ghi:
        return
    if not p["phieu_truoc_id"]:  # bản sửa: `kiem_ca_ban_sua.kiem_ghi_ban_sua`
        await _kiem_lo_quay(conn, identity, co_so, ghi)
    for _i, thuoc, dv, so, gio, lo in ghi:
        if so is None:
            await conn.execute(
                "DELETE FROM public.kiem_ke_ca_dong_lo WHERE kiem_ke_ca_id = $1::uuid"
                " AND drug_batch_id = $2::uuid",
                p["id"],
                lo,
            )
            continue
        luc = gio if gio is not None and p["tao_luc"] <= gio <= bay_gio else bay_gio
        await _ghi_mot_lo(conn, identity.clinic_id, p["id"], thuoc, dv, lo, so, luc)
    for thuoc, dv in sorted({(x[1], x[2]) for x in ghi}):
        await _gop_tong_dong(conn, p["id"], thuoc, dv)


async def _kiem_lo_quay(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    co_so: str,
    ghi: Sequence[DongLo],
) -> None:
    """Mỗi lô gửi lên phải là lô Ở QUẦY của đúng thuốc + đơn vị, ở cơ sở này."""
    for i, thuoc, dv, _so, _gio, lo in ghi:
        if not await conn.fetchval(
            "SELECT 1 FROM public.drug_batch WHERE id = $1::uuid"
            " AND clinic_id = $2::uuid AND location_id = $3::uuid"
            " AND noi_chua = 'QUAY' AND drug_catalog_id = $4::uuid"
            " AND lower(btrim(unit)) = $5",
            lo,
            identity.clinic_id,
            co_so,
            thuoc,
            dv,
        ):
            raise ValidationError(
                f"Dòng {i}: lô này không phải lô ở quầy của thuốc / đơn vị ấy."
            )


async def _ghi_mot_lo(
    conn: asyncpg.Connection,
    clinic_id: str,
    pid: str,
    thuoc: str,
    dv: str,
    lo: str,
    so: Decimal,
    luc: datetime,
) -> None:
    """Mở dòng thuốc (dem 0, tổng gộp sau) nếu chưa có, rồi ghi số của lô. Số không
    đổi thì giữ giờ gõ cũ — mốc sổ của lô không trôi theo mỗi lần tự lưu."""
    await conn.execute(
        "INSERT INTO public.kiem_ke_ca_dong (clinic_id, kiem_ke_ca_id,"
        " drug_catalog_id, don_vi, dem, dem_luc) VALUES ($1::uuid, $2::uuid,"
        " $3::uuid, $4, 0, $5) ON CONFLICT (kiem_ke_ca_id, drug_catalog_id,"
        " don_vi) DO NOTHING",
        clinic_id,
        pid,
        thuoc,
        dv,
        luc,
    )
    await conn.execute(
        "INSERT INTO public.kiem_ke_ca_dong_lo AS l (clinic_id, kiem_ke_ca_id,"
        " drug_catalog_id, don_vi, drug_batch_id, dem, dem_luc) VALUES ($1::uuid,"
        " $2::uuid, $3::uuid, $4, $5::uuid, $6, $7)"
        " ON CONFLICT (kiem_ke_ca_id, drug_batch_id) DO UPDATE"
        " SET dem = EXCLUDED.dem, dem_luc = CASE WHEN l.dem = EXCLUDED.dem"
        " THEN l.dem_luc ELSE EXCLUDED.dem_luc END",
        clinic_id,
        pid,
        thuoc,
        dv,
        lo,
        so,
        luc,
    )


async def _gop_tong_dong(
    conn: asyncpg.Connection, pid: str, thuoc: str, dv: str
) -> None:
    """Dòng thuốc = cộng các lô; không còn lô nào thì bỏ dòng."""
    await conn.execute(
        "UPDATE public.kiem_ke_ca_dong d SET dem = s.dem, dem_luc = s.luc"
        " FROM (SELECT sum(dem) AS dem, max(dem_luc) AS luc"
        " FROM public.kiem_ke_ca_dong_lo WHERE kiem_ke_ca_id = $1::uuid"
        " AND drug_catalog_id = $2::uuid AND don_vi = $3) s"
        " WHERE d.kiem_ke_ca_id = $1::uuid AND d.drug_catalog_id = $2::uuid"
        " AND d.don_vi = $3 AND s.dem IS NOT NULL",
        pid,
        thuoc,
        dv,
    )
    await conn.execute(
        "DELETE FROM public.kiem_ke_ca_dong d WHERE d.kiem_ke_ca_id = $1::uuid"
        " AND d.drug_catalog_id = $2::uuid AND d.don_vi = $3 AND NOT EXISTS"
        " (SELECT 1 FROM public.kiem_ke_ca_dong_lo l WHERE l.kiem_ke_ca_id ="
        " d.kiem_ke_ca_id AND l.drug_catalog_id = d.drug_catalog_id"
        " AND l.don_vi = d.don_vi)",
        pid,
        thuoc,
        dv,
    )


async def bo_lo_cua_dong(
    conn: asyncpg.Connection, pid: str, thuoc: str, dv: str
) -> None:
    """Ghi số theo THUỐC (đường cũ) thì bỏ số theo lô của dòng ấy — hai kiểu không
    cộng lẫn được."""
    await conn.execute(
        "DELETE FROM public.kiem_ke_ca_dong_lo WHERE kiem_ke_ca_id = $1::uuid"
        " AND drug_catalog_id = $2::uuid AND don_vi = $3",
        pid,
        thuoc,
        dv,
    )


async def chep_lo_ca_truoc(conn: asyncpg.Connection, truoc: str, pid: str) -> None:
    """ "Dùng số cuối ca trước": chép cả số từng lô, nhưng chỉ cho dòng vừa được
    chép nguyên (cùng tổng, chưa có lô) — dòng đã gõ tay giữ nguyên. Lô đã về kho thì
    không chép (`_kiem_lo_quay` 422 mọi lần lưu sau) — `kiem_ke.chep.sua_tong`."""
    await conn.execute(
        "INSERT INTO public.kiem_ke_ca_dong_lo (clinic_id, kiem_ke_ca_id,"
        " drug_catalog_id, don_vi, drug_batch_id, dem, dem_luc)"
        " SELECT l.clinic_id, $2::uuid, l.drug_catalog_id, l.don_vi,"
        " l.drug_batch_id, l.dem, k.chot_luc"
        " FROM public.kiem_ke_ca_dong_lo l JOIN public.kiem_ke_ca k"
        " ON k.id = l.kiem_ke_ca_id"
        " JOIN public.drug_batch b ON b.id = l.drug_batch_id AND b.noi_chua = 'QUAY'"
        " JOIN public.kiem_ke_ca_dong cu ON cu.kiem_ke_ca_id = l.kiem_ke_ca_id"
        " AND cu.drug_catalog_id = l.drug_catalog_id AND cu.don_vi = l.don_vi"
        " JOIN public.kiem_ke_ca_dong moi ON moi.kiem_ke_ca_id = $2::uuid"
        " AND moi.drug_catalog_id = l.drug_catalog_id AND moi.don_vi = l.don_vi"
        " AND moi.dem = cu.dem"
        " WHERE l.kiem_ke_ca_id = $1::uuid AND NOT EXISTS (SELECT 1"
        " FROM public.kiem_ke_ca_dong_lo x WHERE x.kiem_ke_ca_id = $2::uuid"
        " AND x.drug_catalog_id = l.drug_catalog_id AND x.don_vi = l.don_vi)",
        truoc,
        pid,
    )


async def doc_lo_phieu(
    conn: asyncpg.Connection, clinic_id: str, pid: str
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """Số đếm từng lô của phiếu, gom theo (thuốc, đơn vị) — để màn vẽ dòng lô."""
    ra: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in await conn.fetch(
        "SELECT l.drug_catalog_id::text AS thuoc, l.don_vi,"
        " l.drug_batch_id::text AS drug_batch_id, b.batch_code, b.expiry_date,"
        " l.dem, l.dem_luc, l.ton_may, l.lech, l.chua_ap"
        " FROM public.kiem_ke_ca_dong_lo l JOIN public.drug_batch b"
        " ON b.id = l.drug_batch_id"
        " WHERE l.kiem_ke_ca_id = $1::uuid AND l.clinic_id = $2::uuid"
        " ORDER BY b.expiry_date NULLS LAST, b.batch_code",
        pid,
        clinic_id,
    ):
        d = dict(r)
        ra.setdefault((d.pop("thuoc"), d.pop("don_vi")), []).append(d)
    return ra


# ── Tính và áp lệch theo lô ──────────────────────────────────────────────


def co_lech(x: dict[str, Any]) -> bool:
    """Dòng cần lý do / cần ghi sổ: lệch tổng, HOẶC lô này thừa lô kia thiếu (tổng
    vẫn khớp nhưng sổ từng lô sai)."""
    return x["lech"] != 0 or any(lo["lech"] != 0 for lo in x.get("lo") or [])


async def ghep_lech_lo(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    co_so: str,
    pid: str,
    ra: list[dict[str, Any]],
    moc_cua: Callable[[datetime | None], datetime],
    loai_vat_ly: Sequence[str],
) -> None:
    """Dòng thuốc có số từng lô: tính sổ + lệch TỪNG LÔ tại mốc của lô đó, rồi đặt
    sổ của dòng = cộng sổ các lô đã đếm. Lô quầy còn hàng mà chưa đếm → 422 (rỗng
    không phải số 0: không đoán là hết)."""
    lo = await conn.fetch(
        "SELECT l.drug_catalog_id::text AS thuoc, l.don_vi,"
        " l.drug_batch_id::text AS lo_id, b.batch_code, l.dem, l.dem_luc,"
        " b.quantity_on_hand AS ton"
        " FROM public.kiem_ke_ca_dong_lo l JOIN public.drug_batch b"
        " ON b.id = l.drug_batch_id"
        " WHERE l.kiem_ke_ca_id = $1::uuid AND l.clinic_id = $2::uuid"
        " ORDER BY b.expiry_date NULLS LAST, b.batch_code",
        pid,
        identity.clinic_id,
    )
    if not lo:
        return
    await _chan_lo_chua_dem(conn, identity.clinic_id, co_so, lo)
    ps = await _so_sau_moc(conn, identity.clinic_id, lo, moc_cua, loai_vat_ly)
    theo_dong: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in lo:
        ton = Decimal(str(r["ton"])) - ps.get(r["lo_id"], Decimal(0))
        dem = Decimal(str(r["dem"]))
        theo_dong.setdefault((r["thuoc"], r["don_vi"]), []).append(
            {
                "drug_batch_id": r["lo_id"],
                "batch_code": r["batch_code"],
                "dem": dem,
                "ton_may": ton,
                "lech": dem - ton,
            }
        )
    for x in ra:
        cac_lo = theo_dong.get((x["thuoc"], x["don_vi"]))
        if cac_lo:
            x["lo"] = cac_lo
            x["ton_may"] = sum((lo["ton_may"] for lo in cac_lo), Decimal(0))
            x["lech"] = x["dem"] + x["n"] - x["ton_may"]


async def _so_sau_moc(
    conn: asyncpg.Connection,
    clinic_id: str,
    lo: Sequence[Any],
    moc_cua: Callable[[datetime | None], datetime],
    loai_vat_ly: Sequence[str],
) -> dict[str, Decimal]:
    """Cộng sổ vật lý (trừ ADJUST) của mỗi lô SAU mốc của chính lô đó — cùng định
    nghĩa "sổ tại lúc đếm" như dòng thuốc ở `_tinh_lech`, chỉ khác mốc riêng."""
    return {
        r["lo"]: Decimal(str(r["so"]))
        for r in await conn.fetch(
            "WITH d AS (SELECT * FROM unnest($1::uuid[], $2::timestamptz[])"
            " AS d(lo, moc)) SELECT d.lo::text AS lo, coalesce(sum(t.quantity), 0)"
            " AS so FROM d LEFT JOIN public.inventory_txn t ON t.drug_batch_id = d.lo"
            " AND t.clinic_id = $3::uuid AND t.performed_at > d.moc"
            " AND t.txn_type = ANY($4::text[]) GROUP BY 1",
            [r["lo_id"] for r in lo],
            [moc_cua(r["dem_luc"]) for r in lo],
            clinic_id,
            [x for x in loai_vat_ly if x != "ADJUST"],
        )
    }


async def _chan_lo_chua_dem(
    conn: asyncpg.Connection, clinic_id: str, co_so: str, lo: Sequence[Any]
) -> None:
    """Thuốc đã đếm theo lô mà còn lô quầy có hàng chưa đếm → 422."""
    khoa = sorted({(r["thuoc"], r["don_vi"]) for r in lo})
    sot = await conn.fetch(
        "SELECT c.name_raw AS ten, b.batch_code FROM public.drug_batch b"
        " JOIN public.drug_catalog c ON c.id = b.drug_catalog_id"
        " WHERE b.clinic_id = $1::uuid AND b.location_id = $2::uuid"
        " AND b.noi_chua = 'QUAY' AND b.quantity_on_hand > 0"
        " AND (b.drug_catalog_id::text, lower(btrim(b.unit)))"
        " IN (SELECT * FROM unnest($3::text[], $4::text[]))"
        " AND b.id <> ALL($5::uuid[]) ORDER BY 1, 2",
        clinic_id,
        co_so,
        [k[0] for k in khoa],
        [k[1] for k in khoa],
        [r["lo_id"] for r in lo],
    )
    if sot:
        ds = ", ".join(f"{r['ten']} lô {r['batch_code']}" for r in sot[:5])
        raise ValidationError(
            f"Còn lô chưa đếm: {ds}"
            + (f" và {len(sot) - 5} lô khác" if len(sot) > 5 else "")
            + " — nhập số đếm (0 nếu không còn trên kệ)."
        )


async def ap_lech_dong(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    co_so: str,
    pid: str,
    x: dict[str, Any],
    ly: str,
) -> tuple[Decimal, str | None, dict[str, Decimal]]:
    """Áp lệch một dòng lúc chốt (người gọi đã khoá lô). Có số từng lô → ghi thẳng
    vào lô; phần còn lại (đã giao chưa gắn lô — không thuộc lô nào) và dòng không có
    lô → cách chia cũ. Trả (tổng đã ghi, câu phần chưa ghi được, đã ghi theo lô)."""
    thieu: str | None
    if not x.get("lo"):
        da_ap, _, thieu = await ap_lech_chia(
            conn, identity, co_so, x["thuoc"], x["don_vi"], x["lech"], pid, ly
        )
        return da_ap, thieu, {}
    da_ap = Decimal(0)
    thieu = None
    theo_lo: dict[str, Decimal] = {}
    for lo in x["lo"]:
        can: Decimal = lo["lech"]
        b = await conn.fetchrow(
            "SELECT quantity_on_hand AS ton, noi_chua FROM public.drug_batch"
            " WHERE id = $1::uuid",
            lo["drug_batch_id"],
        )
        # Lô đã rời quầy (bản sửa chốt sau khi chuyển kho): không sửa sổ kho từ đây.
        o_quay = b["noi_chua"] == "QUAY"
        ap = can if o_quay and can > 0 else Decimal(0)
        if o_quay and can < 0:
            ap = -min(max(Decimal(str(b["ton"])), Decimal(0)), -can)
        if ap != 0:
            await ghi_adjust(conn, identity, lo["drug_batch_id"], ap, pid, ly)
        if ap != can:
            thieu = KHONG_DU_TON if o_quay else LO_ROI_QUAY
        theo_lo[lo["drug_batch_id"]] = ap
        da_ap += ap
    du = x["lech"] - sum((lo["lech"] for lo in x["lo"]), Decimal(0))
    if du != 0:
        them, _, t = await ap_lech_chia(
            conn, identity, co_so, x["thuoc"], x["don_vi"], du, pid, ly
        )
        da_ap += them
        thieu = thieu or t
    return da_ap, thieu, theo_lo


async def luu_so_lo(
    conn: asyncpg.Connection, pid: str, x: dict[str, Any], da_ap: dict[str, Decimal]
) -> None:
    """Lúc chốt: ghi sổ tại mốc, lệch và phần chưa áp của từng lô (dòng chụp để xem
    lại — không phải số tồn)."""
    for lo in x.get("lo") or []:
        con = lo["lech"] - da_ap.get(lo["drug_batch_id"], Decimal(0))
        await conn.execute(
            "UPDATE public.kiem_ke_ca_dong_lo SET ton_may = $3, lech = $4,"
            " chua_ap = $5 WHERE kiem_ke_ca_id = $1::uuid AND drug_batch_id = $2::uuid",
            pid,
            lo["drug_batch_id"],
            lo["ton_may"],
            lo["lech"],
            con or None,
        )
