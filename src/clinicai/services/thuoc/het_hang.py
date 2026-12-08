"""Còn bao nhiêu — MỘT chỗ tính cho kê đơn, hoá đơn quầy và giao
(Tuyền chốt 30/11/2026, `docs/KE-HOACH-CHAN-BAN-THUOC-HET-LO.md`).

Danh mục & giá chỉ là menu; có hàng hay không do LÔ THẬT của cơ sở lượt quyết.
Hàng của một dòng, theo đơn vị của DÒNG, chia theo nơi (`chia_lo`):

  lô QUẦY + lô KHO (KHO chỉ khi cơ sở đã tách kho) còn tồn, còn hạn, đổi được về
  đơn vị dòng (`QuyDoiDong`), lấy theo `drug_batch_kha_dung` (đã trừ phân lô đang
  giữ cho lần thu chờ / đã bán chưa giao)
  − thuốc đã giao CHƯA gắn lô (`thuoc_giao_chua_gan_lo`, nợ cũ trước 30/11: đã rời
    kệ mà sổ chưa biết — gán lô xong là hết trừ)
  − chuyển khoản CHỜ XÁC MINH không phân lô: thu rồi, chờ tiền về — hàng đã hứa
    cho khách đó, khách khác không lấy mất.
  Phần trừ ăn vào QUẦY trước, vượt quầy thì ăn vào KHO.

Hai câu hỏi, hai hàm:
  * BÁN / GIAO được bao nhiêu (`con_ban_duoc`, `chon_lo_giao`) — CHỈ lô QUẦY
    (Tuyền 08/12: kho còn thì phải chuyển kho → quầy trước; bỏ luật 16/11 "quầy
    thiếu thì tự lấy ở kho"). Thiếu là từ chối, câu nói rõ kho còn bao nhiêu.
  * BÀN KHÁM có nên cảnh báo "hết" không (`con_o_kho_quay`) — quầy + kho: bác sĩ
    kê thoải mái thuốc kho còn, việc chuyển ra quầy là của người kho.

Vật tư (`vat_tu_trung_ma.thuoc_la_vat_tu`) MIỄN luật này: tồn âm được phép (Quang
chốt) — người gọi bỏ qua trước khi hỏi.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

import asyncpg

from clinicai.api.exceptions import ConflictError
from clinicai.core.clock import now_vn
from clinicai.services.don_vi_thuoc import (
    SAU_SO_LE,
    QuyDoiDong,
    cau_thieu_quy_doi,
    so_de_doc,
)

#: Lý do khoá dòng hoá đơn khi không còn gì để bán.
HET = "Hết ở quầy và kho — không thu"
KHONG = Decimal(0)

#: Lô có thể bán / giao của một cơ sở — CÙNG điều kiện với khoá lô lúc giao.
_LO_BAN_DUOC = """
       b.clinic_id = $1::uuid
   AND (b.noi_chua = 'QUAY'
        OR (b.noi_chua = 'KHO' AND coalesce(l.tach_kho_quay, false)))
   AND b.quantity_on_hand > 0
   AND (b.expiry_date IS NULL OR b.expiry_date >= $2::date)
"""

_LO_SQL = f"""
SELECT b.location_id::text AS co_so, b.drug_catalog_id::text AS thuoc,
       b.id::text AS id, b.batch_code, b.expiry_date, b.unit, b.noi_chua,
       public.drug_batch_kha_dung(b.clinic_id, b.id) AS kha_dung
  FROM public.drug_batch b
  JOIN public.clinic_location l ON l.id = b.location_id AND l.clinic_id = b.clinic_id
 WHERE {_LO_BAN_DUOC}
   AND b.location_id = ANY($3::uuid[]) AND b.drug_catalog_id = ANY($4::uuid[])
 ORDER BY b.noi_chua = 'KHO', b.expiry_date NULLS LAST, b.batch_code, b.id
"""

_GIU_SQL = """
SELECT public.co_so_cua_luot(g.clinic_id, p.visit_id)::text AS co_so,
       g.drug_catalog_id::text AS thuoc, p.unit, sum(g.so_luong) AS so
  FROM public.thuoc_giao_no_mo g
  JOIN public.prescription p ON p.id = g.prescription_id
  /* rx:gom-ca-lich-su: thuốc đã rời kệ vẫn trừ dù dòng đơn sau đó bị bác sĩ
     đính chính */
 WHERE g.clinic_id = $1::uuid AND g.drug_catalog_id = ANY($2::uuid[])
 GROUP BY 1, 2, 3
UNION ALL
SELECT public.co_so_cua_luot(c.clinic_id, c.visit_id)::text,
       bl.drug_catalog_id::text, bl.unit, sum(bl.quantity)
  FROM public.payment_bill_line bl
  JOIN public.payment_cycle c
    ON c.clinic_id = bl.clinic_id AND c.payment_cycle_id = bl.payment_cycle_id
 WHERE bl.clinic_id = $1::uuid AND bl.drug_catalog_id = ANY($2::uuid[])
   AND bl.kind = 'thuoc' AND bl.source_type = 'prescription'
   AND c.status = 'PENDING_VERIFICATION'
   -- Lần chờ ĐÃ phân lô thì `drug_batch_kha_dung` đã trừ — không trừ hai lần.
   AND NOT EXISTS (SELECT 1 FROM public.prescription_allocation a
                    WHERE a.clinic_id = c.clinic_id
                      AND a.payment_cycle_id = c.payment_cycle_id
                      AND a.released_at IS NULL)
 GROUP BY 1, 2, 3
"""


@dataclass(frozen=True)
class LoBan:
    id: str
    batch_code: str | None
    expiry_date: date | None
    unit: str | None
    noi_chua: str
    kha_dung: Decimal


@dataclass
class TonThuoc:
    """Hàng của MỘT thuốc ở MỘT cơ sở."""

    #: QUẦY trước, rồi KHO; trong mỗi nơi lô hạn gần nhất (FEFO).
    lo: list[LoBan] = field(default_factory=list)
    #: (số, đơn vị của dòng ghi) đã hứa / đã rời kệ mà lô chưa trừ.
    giu: list[tuple[Decimal, str | None]] = field(default_factory=list)


Giu = Iterable[tuple[Decimal, str | None]]


def chia_lo(
    ton: TonThuoc, doi: QuyDoiDong, them_giu: Giu = ()
) -> tuple[list[tuple[LoBan, Decimal]], dict[str, Decimal]]:
    """(lô đổi được kèm số sẵn THEO ĐƠN VỊ DÒNG, số còn bán được theo nơi). Thuần.

    Lô đổi không được về đơn vị dòng (thiếu hệ số) bị bỏ qua, không đoán."""
    lo = [(b, b.kha_dung / ty) for b in ton.lo if (ty := doi.ty_le(b.unit))]
    giu = sum(
        (
            doi.so_dong(so, doi.bang.don_vi_dong(dv)) or KHONG
            for so, dv in [*ton.giu, *them_giu]
        ),
        KHONG,
    )
    quay = sum((s for b, s in lo if b.noi_chua == "QUAY"), KHONG)
    kho = sum((s for b, s in lo if b.noi_chua == "KHO"), KHONG)
    # Phần đã hứa ăn vào QUẦY trước; vượt quầy (quầy đã âm thật) ăn tiếp vào KHO.
    return lo, {
        "QUAY": max(quay - giu, KHONG),
        "KHO": max(kho - max(giu - quay, KHONG), KHONG),
    }


def con_ban_duoc(ton: TonThuoc, doi: QuyDoiDong, them_giu: Giu = ()) -> Decimal:
    """Số BÁN / GIAO được ngay, theo đơn vị dòng (`doi`): chỉ lô QUẦY. Thuần."""
    return chia_lo(ton, doi, them_giu)[1]["QUAY"]


def con_o_kho_quay(ton: TonThuoc, doi: QuyDoiDong, them_giu: Giu = ()) -> Decimal:
    """Số còn ở quầy + kho (đơn vị dòng) — chỉ để bàn khám cảnh báo "hết". Thuần."""
    return sum(chia_lo(ton, doi, them_giu)[1].values(), KHONG)


def het_o_quay(ton: TonThuoc, doi: QuyDoiDong, them_giu: Giu = ()) -> bool:
    """Quầy không còn gì bán được (kho còn hay không) — quầy hiện ô tick BỎ.
    Lô không đổi được đơn vị thì KHÔNG nói là hết: phải khai hệ số, không đoán."""
    return _cau_don_vi(ton, doi) is None and con_ban_duoc(ton, doi, them_giu) <= 0


def _cau_don_vi(ton: TonThuoc, doi: QuyDoiDong) -> str | None:
    """Có lô mà không đổi được về đơn vị dòng: nói việc phải làm."""
    if not any(doi.ty_le(b.unit) is None for b in ton.lo):
        return None
    return cau_thieu_quy_doi(doi, [b.unit for b in ton.lo])


def ly_do_thieu(
    ton: TonThuoc, doi: QuyDoiDong, con: Decimal, het: str = HET, them_giu: Giu = ()
) -> str:
    """Câu cho dòng không đủ hàng; `con` = số bán được ở quầy (đơn vị dòng).

    Thiếu một phần: KHOÁ dòng, không tự hạ số (Tuyền 30/11, cách A) — người thu
    sửa số lượng rồi thu. Kho còn thì nói kho còn bao nhiêu để người thu nhờ
    chuyển kho → quầy (Tuyền 08/12)."""

    def doc(x: Decimal) -> str:
        return so_de_doc(x, doi.he_so_dong, doi.bang.goc, doi.don_vi)

    kho = chia_lo(ton, doi, them_giu)[1]["KHO"]
    if con <= 0:
        cau = _cau_don_vi(ton, doi)
        if cau:
            return cau
        if kho > 0:
            return f"Quầy hết — kho còn {doc(kho)}, chuyển kho → quầy rồi thu"
        return het
    c = doc(con)
    them = f" (kho còn {doc(kho)}: chuyển kho → quầy để bán đủ)" if kho > 0 else ""
    return f"Chỉ còn {c} — sửa số lượng còn {c} để thu{them}"


def ly_do_khoa_dong(
    ton: TonThuoc, doi: QuyDoiDong, so: Decimal, them_giu: Giu = ()
) -> str | None:
    """Vì sao dòng `so` (đơn vị dòng) KHÔNG bán được lúc này; None = bán được.

    Đủ số mà lô không tách lẻ đúng số ấy (thùng 3000 ml bán 1 ml) cũng là không bán
    được: hoá đơn mở mà giao từ chối thì khách trả tiền không nhận thuốc."""
    giu = list(them_giu)
    con = con_ban_duoc(ton, doi, giu)
    if con < so:
        return ly_do_thieu(ton, doi, con, them_giu=giu)
    try:
        chon_lo_giao(ton, doi, so, giu)
    except ConflictError:
        return "Lô không tách lẻ đúng số này — sửa số lượng theo đơn vị của lô để thu"
    return None


def sua_so_mo_khoa(
    ton: TonThuoc, doi: QuyDoiDong, so: Decimal, them_giu: Giu = ()
) -> bool:
    """Dòng khoá có MỞ được bằng cách hạ số lượng không — đúng khi lý do là "Chỉ còn
    N" (còn một phần). Hết hẳn, thiếu hệ số đơn vị, hay đủ số mà lô không tách lẻ:
    hạ số không giúp gì → False. Màn quầy chỉ đọc cờ này để mở / khoá ô số lượng."""
    if ly_do_khoa_dong(ton, doi, so, them_giu) is None:
        return False
    return Decimal(0) < con_ban_duoc(ton, doi, them_giu) < so


def chon_lo_giao(
    ton: TonThuoc, doi: QuyDoiDong, luong: Decimal, them_giu: Giu = ()
) -> list[tuple[LoBan, Decimal]]:
    """Giao `luong` (đơn vị dòng): CHỈ lô QUẦY, hạn gần nhất trước (Tuyền 08/12).

    Trả [(lô, số trừ ở lô theo đơn vị LÔ)]. Quầy không đủ → ConflictError, không
    giao phần nào — kho còn thì câu từ chối nói chuyển kho → quầy."""
    lo, san = chia_lo(ton, doi, them_giu)
    con = luong
    ra: list[tuple[LoBan, Decimal]] = []
    for b, s in lo:
        if con <= 0:
            break
        if b.noi_chua != "QUAY" or san["QUAY"] <= 0:
            continue
        lay = min(con, san[b.noi_chua], s)
        tru = doi.so_lo(lay, b.unit) if lay > 0 else None
        if not tru:
            continue
        ra.append((b, tru))
        con -= lay
        san[b.noi_chua] -= lay
    if con.quantize(SAU_SO_LE) > 0:
        co = luong - con if ra else con_ban_duoc(ton, doi, them_giu)
        raise ConflictError(cau_giao_thieu(ton, doi, co, luong, san["KHO"]))
    return ra


def cau_giao_thieu(
    ton: TonThuoc, doi: QuyDoiDong, co: Decimal, luong: Decimal, kho: Decimal = KHONG
) -> str:
    """Câu từ chối giao (nút Giao / tự giao lúc thu); `co` = quầy, `kho` = kho."""
    don_vi = _cau_don_vi(ton, doi)
    if don_vi:
        return f"Chưa giao được — {don_vi}"

    def doc(x: Decimal) -> str:
        return so_de_doc(x, doi.he_so_dong, doi.bang.goc, doi.don_vi)

    if kho > 0:
        return (
            f"Quầy còn {doc(max(co, KHONG))}, không đủ {doc(luong)} để giao — kho "
            f"còn {doc(kho)}: chuyển kho → quầy rồi giao lại."
        )
    return (
        f"Hết ở quầy và kho — còn {doc(max(co, KHONG))}, không đủ {doc(luong)} để "
        "giao. Nhập lô hoặc chuyển kho → quầy rồi giao lại."
    )


async def doc_hang_ban_duoc(
    conn: asyncpg.Connection, clinic_id: str, cap: Iterable[tuple[Any, Any]]
) -> dict[tuple[str, str], TonThuoc]:
    """Hàng của từng cặp (cơ sở, thuốc) — HAI câu SQL cho cả danh sách."""
    ton = {(str(c), str(t)): TonThuoc() for c, t in cap if c and t}
    if not ton:
        return ton
    co_so = sorted({c for c, _ in ton})
    thuoc = sorted({t for _, t in ton})
    for r in await conn.fetch(_LO_SQL, clinic_id, now_vn().date(), co_so, thuoc):
        o = ton.get((r["co_so"], r["thuoc"]))
        if o is not None:
            o.lo.append(
                LoBan(
                    id=r["id"],
                    batch_code=r["batch_code"],
                    expiry_date=r["expiry_date"],
                    unit=r["unit"],
                    noi_chua=r["noi_chua"],
                    kha_dung=Decimal(str(r["kha_dung"] or 0)),
                )
            )
    for r in await conn.fetch(_GIU_SQL, clinic_id, thuoc):
        for (c, t), o in ton.items():
            # Lượt không rõ cơ sở: tính cho mọi cơ sở (như sổ chờ gán lô trước đây).
            if t == r["thuoc"] and r["co_so"] in (None, c):
                o.giu.append((Decimal(str(r["so"])), r["unit"]))
    return ton


async def khoa_lo_de_giao(
    conn: Any, *, clinic_id: str, co_so: str | None, thuoc_ids: Sequence[Any]
) -> list[str]:
    """Khoá (FOR UPDATE, id tăng dần, MỘT câu) mọi lô có thể giao của các thuốc này
    ở cơ sở `co_so` — cùng điều kiện với `doc_hang_ban_duoc`. Trả id các lô.

    Một lần thu nhiều thuốc gọi hàm này cho MỌI thuốc trước khi dựng hoá đơn / giao
    từng dòng: khoá theo từng thuốc một thì kiểm ca / hoàn tác kiểm kho / lần thu
    khác (cũng khoá nhiều thuốc theo id) có thể khoá chéo → deadlock."""
    ds = sorted({str(t) for t in thuoc_ids if t})
    if not ds or not co_so:
        return []
    rows = await conn.fetch(
        "SELECT b.id::text AS id FROM public.drug_batch b"
        " JOIN public.clinic_location l"
        "   ON l.id = b.location_id AND l.clinic_id = b.clinic_id"
        f" WHERE {_LO_BAN_DUOC}"
        "   AND b.location_id = $3::uuid AND b.drug_catalog_id = ANY($4::uuid[])"
        " ORDER BY b.id FOR UPDATE OF b",
        clinic_id,
        now_vn().date(),
        co_so,
        ds,
    )
    return [r["id"] for r in rows]


async def khoa_lo_cua_luot(
    conn: asyncpg.Connection, *, clinic_id: str, visit_id: str
) -> None:
    """Lần thu tiền thuốc: khoá lô mọi thuốc của lượt TRƯỚC khi dựng hoá đơn.

    Cơ sở = `co_so_cua_luot`, KHÔNG lùi về cơ sở người bấm — cùng một luật với hoá
    đơn, kê đơn và giao: lượt không rõ cơ sở thì không có hàng (prod 30/11: 0/1031
    lượt như vậy).

    Hai quầy thu cùng lúc giành lô cuối: quầy sau xếp hàng ở đây, dựng hoá đơn khi
    quầy trước đã giao xong — dòng ấy thành KHOÁ, dấu hoá đơn đổi → HOA_DON_DOI.
    Không ai thu tiền cho thuốc không giao được. Thứ tự khoá: lượt → lô."""
    r = await conn.fetchrow(
        "SELECT public.co_so_cua_luot($1::uuid, $2::uuid)::text AS co_so,"
        "       array_agg(DISTINCT p.drug_catalog_id::text) AS thuoc"
        "  FROM public.prescription p"
        " WHERE p.clinic_id = $1::uuid AND p.visit_id = $2::uuid"
        "   AND p.removed_at IS NULL AND p.drug_catalog_id IS NOT NULL",
        clinic_id,
        visit_id,
    )
    try:
        await khoa_lo_de_giao(
            conn,
            clinic_id=clinic_id,
            co_so=r["co_so"] if r else None,
            thuoc_ids=list((r["thuoc"] if r else None) or []),
        )
    except asyncpg.DeadlockDetectedError as exc:
        # Bên khác (kiểm ca, chuyển kho) khoá ngược thứ tự: lần thu chưa ghi gì —
        # từ chối sạch, bấm lại là được; không 500, không PAID mà không giao.
        raise ConflictError(
            "Kho đang có thao tác khác trên cùng thuốc — bấm Thu lại sau vài giây."
        ) from exc


__all__ = [
    "HET",
    "LoBan",
    "TonThuoc",
    "chia_lo",
    "chon_lo_giao",
    "con_ban_duoc",
    "con_o_kho_quay",
    "doc_hang_ban_duoc",
    "het_o_quay",
    "khoa_lo_cua_luot",
    "khoa_lo_de_giao",
    "ly_do_khoa_dong",
    "ly_do_thieu",
    "sua_so_mo_khoa",
]
