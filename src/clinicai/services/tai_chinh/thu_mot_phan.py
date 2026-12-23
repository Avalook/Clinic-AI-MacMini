"""Khách trả THIẾU hoặc trả DƯ một hoá đơn dịch vụ (tài liệu nghiệp vụ AC03, AC04).

``thuc_thu`` = số khách trả lần này. So với số phải thu của hoá đơn (sau giảm giá):

- thiếu: tiền chia vào từng dòng theo thứ tự (dòng bắt buộc trả đủ trước, rồi phần
  thiếu của lần trước, rồi các dòng còn lại); phần chưa trả ghi ``con_no`` trên dòng.
  Lần sau quầy hiện đúng phần ấy ("… (trả nốt)"), dòng mới trỏ về dòng cũ (``tra_cho``).
- dư: phần dư là một dòng ``nap_vi`` — tiền vào két, không phải doanh thu, vào ví.

Dòng nào còn thiếu bao nhiêu chỉ khung nhìn ``payment_dong_con_thieu`` trả lời.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import TYPE_CHECKING, Any

import asyncpg

from clinicai.api.exceptions import ConflictError, ValidationError
from clinicai.services.phan_thu import TRA_VI

if TYPE_CHECKING:  # bill_service gọi module này — không import ngược lúc chạy
    from clinicai.services.bill_service import DongHoaDon, HoaDon

NAP_VI = "nap_vi"
TEN_NAP_VI = "Tiền gửi vào ví"
#: Dòng được phép trả thiếu — cùng tập CHECK ``payment_bill_line_con_no_hop_le``.
TRA_THIEU_DUOC = frozenset({"exam", "service_order", "phu_thu"})


@dataclasses.dataclass(frozen=True)
class SoThu:
    """Kết quả so số khách trả với số phải thu."""

    thuc_thu: int
    con_no: int = 0
    gui_vi: int = 0


def doc_thuc_thu(raw: object, kind: str) -> int | None:
    """Số khách trả lần này; ``None`` = trả đúng hoá đơn. Rác / ≤ 0 → 422. Chỉ tiền
    dịch vụ trả thiếu / dư được: thuốc giao tại quầy phải trả đủ."""
    if raw is None:
        return None
    if kind != "dich_vu":
        raise ValidationError("Tiền thuốc phải trả đủ theo hoá đơn.")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValidationError("Số khách trả không hợp lệ.")
    if not (0 < raw < 10**11) or raw != int(raw):
        raise ValidationError("Số khách trả phải là số đồng lớn hơn 0.")
    return int(raw)


def gui_lai_dung_so(cho: Mapping[str, Any], thuc_thu: int | None) -> bool:
    """Lệnh gửi lại có cùng SỐ TIỀN với lần đang chờ xác minh không (``None`` = trả
    đúng hoá đơn). Khác số thì không phải lần gửi lại. Thuần."""
    if thuc_thu is None:
        return int(cho["con_no"]) == 0 and int(cho["gui_vi"]) == 0
    return int(cho["amount"]) == thuc_thu


def so_thu(phai_thu: int, thuc_thu: int | None, method: str) -> SoThu:
    """So số khách trả với số phải thu. Thuần."""
    if thuc_thu is None or thuc_thu == phai_thu:
        return SoThu(phai_thu)
    if thuc_thu < phai_thu:
        return SoThu(thuc_thu, con_no=phai_thu - thuc_thu)
    if phai_thu <= 0:
        raise ValidationError("Hoá đơn này không còn khoản phải thu.")
    if method == TRA_VI:
        raise ValidationError("Trả bằng ví thì không trả dư được.")
    return SoThu(thuc_thu, gui_vi=thuc_thu - phai_thu)


def chia_con_no(
    dong: Sequence[DongHoaDon], phan_giam: Sequence[int], con_no: int
) -> list[int]:
    """Phần CÒN THIẾU của từng dòng, tổng đúng bằng ``con_no``. Thuần.

    Trả đủ trước: dòng không được thiếu (vật tư, liệu trình trả trước), rồi phần
    thiếu của lần trước, rồi theo thứ tự hoá đơn — nên phần thiếu dồn về cuối."""
    thieu = [0] * len(dong)
    if con_no <= 0:
        return thieu
    con = con_no
    # Gán phần thiếu từ dòng cuối lên: dòng thường trước, dòng trả nốt sau.
    thu_tu = [i for i in reversed(range(len(dong))) if dong[i].tra_cho is None]
    thu_tu += [i for i in reversed(range(len(dong))) if dong[i].tra_cho is not None]
    for i in thu_tu:
        d = dong[i]
        if d.source_type not in TRA_THIEU_DUOC or d.thanh_tien is None:
            continue
        thieu[i] = min(con, max(int(d.thanh_tien) - phan_giam[i], 0))
        con -= thieu[i]
    if con > 0:
        raise ValidationError(
            "Vật tư và liệu trình trả trước phải trả đủ — khách trả lần này ít nhất"
            f" {_phai_tra_du(dong, phan_giam):,}đ.".replace(",", ".")
        )
    return thieu


def _phai_tra_du(dong: Sequence[DongHoaDon], phan_giam: Sequence[int]) -> int:
    return sum(
        int(d.thanh_tien or 0) - phan_giam[i]
        for i, d in enumerate(dong)
        if d.source_type not in TRA_THIEU_DUOC
    )


def dong_tra_not(r: Mapping[str, object]) -> DongHoaDon:
    """Một dòng còn thiếu → dòng hoá đơn. Một món, giá = phần còn thiếu."""
    from clinicai.services.bill_service import CLINIC, DongHoaDon

    tien = Decimal(str(r["con_no"]))
    ten = str(r["name_snapshot"])
    return DongHoaDon(
        source_type=str(r["source_type"]),
        source_id=str(r["source_id"]),
        ten=ten if ten.endswith(" (trả nốt)") else f"{ten} (trả nốt)",
        so_luong=Decimal(1),
        don_vi=None,
        don_gia=tien,
        thanh_tien=tien,
        ben_thu=CLINIC,
        ma=f"tra-not|{r['line_id']}",
        order_id=str(r["order_id"]) if r["order_id"] else None,
        tra_cho=str(r["line_id"]),
    )


_CON_THIEU_SQL = """
SELECT visit_id::text AS visit_id, line_id::text AS line_id, source_type, source_id,
       name_snapshot, con_no, order_id::text AS order_id
  FROM public.payment_dong_con_thieu
 WHERE clinic_id = $1::uuid AND visit_id = ANY($2::uuid[])
 ORDER BY created_at, line_id
"""


async def them_phan_thieu(
    conn: asyncpg.Connection, clinic_id: str, hoa_don: Mapping[str, HoaDon]
) -> None:
    """Thêm tại chỗ phần còn thiếu của các lần thu trước vào hoá đơn còn phải thu."""
    for r in await conn.fetch(_CON_THIEU_SQL, clinic_id, list(hoa_don)):
        hd = hoa_don[r["visit_id"]]
        hd.dong.append(dong_tra_not(r))


async def con_thieu_theo_nguon(
    conn: asyncpg.Connection, clinic_id: str, visit_ids: Sequence[str]
) -> dict[tuple[str, str], int]:
    """(loại nguồn, mã nguồn) → số còn thiếu sau các lần thu một phần."""
    return {
        (r["source_type"], r["source_id"]): int(r["con_no"])
        for r in await conn.fetch(_CON_THIEU_SQL, clinic_id, list(visit_ids))
    }


async def thay_dong_tra_not(
    conn: asyncpg.Connection, clinic_id: str, cycle_id: str, hd: HoaDon
) -> HoaDon:
    """Hoá đơn dựng lại theo ảnh chụp (xác minh CK): dòng TRẢ NỐT lấy đúng phần
    thiếu của dòng cha, không lấy giá đủ của dịch vụ."""
    rows = await conn.fetch(
        """
        SELECT bl.source_type, bl.source_id, cha.name_snapshot, cha.con_no,
               cha.id::text AS line_id, NULL AS order_id
          FROM public.payment_bill_line bl
          JOIN public.payment_bill_line cha ON cha.id = bl.tra_cho
         WHERE bl.clinic_id = $1::uuid AND bl.payment_cycle_id = $2::uuid
        """,
        clinic_id,
        cycle_id,
    )
    if rows:
        khoa = {(r["source_type"], r["source_id"]) for r in rows}
        hd.dong = [d for d in hd.dong if (d.source_type, d.source_id) not in khoa]
        hd.dong += [dong_tra_not(r) for r in rows]
    return hd


async def ghi_dong_nap_vi(
    conn: asyncpg.Connection,
    clinic_id: str,
    payment_cycle_id: str,
    visit_id: str,
    gui_vi: int,
) -> None:
    """Dòng tiền gửi vào ví của lần thu này (không có thì thôi)."""
    if gui_vi <= 0:
        return
    await conn.execute(
        """
        INSERT INTO public.payment_bill_line (
            clinic_id, payment_cycle_id, visit_id, kind, source_type, source_id,
            name_snapshot, quantity, unit_price, line_total, billing_owner)
        VALUES ($1::uuid, $2::uuid, $3::uuid, 'dich_vu', $4, $2::text, $5, 1,
                $6, $6, 'CLINIC')
        """,
        clinic_id,
        payment_cycle_id,
        visit_id,
        NAP_VI,
        TEN_NAP_VI,
        gui_vi,
    )


async def chan_da_tra_not(
    conn: asyncpg.Connection, clinic_id: str, payment_cycle_id: str, kind: str
) -> None:
    """Lần thu đã có lần trả nốt sau nó → 409, phải hoàn tác lần sau trước. Postgres
    ép lần cuối (``payment_cycle_giu_chuoi_tra_not``). Thuốc luôn trả đủ → bỏ qua."""
    if kind != "dich_vu":
        return
    if await conn.fetchval(
        """
        SELECT EXISTS (
            SELECT 1 FROM public.payment_bill_line cha
              JOIN public.payment_bill_line con ON con.tra_cho = cha.id
              JOIN public.payment_cycle c
                ON c.clinic_id = con.clinic_id
               AND c.payment_cycle_id = con.payment_cycle_id
             WHERE cha.clinic_id = $1::uuid AND cha.payment_cycle_id = $2::uuid
               AND c.status IN ('PAID', 'PENDING_VERIFICATION'))
        """,
        clinic_id,
        payment_cycle_id,
    ):
        raise ConflictError(
            "Khách đã trả nốt phần thiếu ở lần thu sau — hoàn tác lần thu sau trước."
        )
    # Quản lý đã xoá phần thiếu của phiếu này: huỷ phiếu thì khoản nợ lớn lên mà lần
    # xoá vẫn trừ số cũ — thu lại sẽ trừ hai lần. Khoá lượt giữ thứ tự với xoá nợ.
    if await conn.fetchval(
        """
        SELECT EXISTS (
            SELECT 1 FROM public.payment_bill_line bl
              JOIN public.xoa_no x
                ON x.clinic_id = bl.clinic_id AND x.visit_id = bl.visit_id
               AND x.khoi_phuc_luc IS NULL
             CROSS JOIN LATERAL jsonb_to_recordset(x.dong)
                   AS d(nguon_loai text, nguon_id text)
             WHERE bl.clinic_id = $1::uuid AND bl.payment_cycle_id = $2::uuid
               AND bl.source_type = d.nguon_loai AND bl.source_id = d.nguon_id)
        """,
        clinic_id,
        payment_cycle_id,
    ):
        raise ConflictError(
            "Quản lý đã xoá phần nợ còn thiếu của phiếu này — khôi phục nợ ở màn Nợ và"
            " ví trước, rồi mới huỷ phiếu."
        )


__all__ = [
    "NAP_VI",
    "SoThu",
    "chan_da_tra_not",
    "chia_con_no",
    "con_thieu_theo_nguon",
    "doc_thuc_thu",
    "dong_tra_not",
    "ghi_dong_nap_vi",
    "gui_lai_dung_so",
    "so_thu",
    "thay_dong_tra_not",
    "them_phan_thieu",
]
