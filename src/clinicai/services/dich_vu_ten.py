"""Tên dịch vụ đổi được, tên cũ giữ lại để tìm (Tuyền 18/12/2026).

Mã dịch vụ (`service_code`) là khoá và không đổi; tên chỉ là nhãn. Đổi tên ở
Bảng giá → tên trước dồn vào `service_price.ten_cu` ("A; B"), nhân viên gõ tên cũ
vẫn tìm ra. Chỉ định / hoá đơn đã lập giữ tên đã chụp — không sửa quá khứ.

Chỗ nào còn phải nhận ra một dịch vụ qua TÊN ĐÃ CHỤP (dòng khám gộp cũ chỉ lưu
chữ) thì so `khoa_ten_chup(tên chụp)` với `cac_khoa_ten` — tên hiện tại cộng mọi
tên cũ — chứ không chỉ tên hiện tại, nếu không đổi tên xong là coi phần đã thu
như chưa thu (thu tiền hai lần).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from typing import Any

import asyncpg

from clinicai.api.exceptions import ConflictError, NotFoundError, ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.services.audit import record_event

TRAN_TEN = 300
TRAN_TEN_CU = 500
TRAN_MO_TA = 2000
_TACH = re.compile(r"[;\n]")


def _gop_trang(s: str) -> str:
    return " ".join((s or "").split())


def khoa_ten_dich_vu(ten: str) -> str:
    """Tên chuẩn hoá — y hệt hàm SQL `khoa_ten_dich_vu` (NFC, thường, gộp khoảng
    trắng). Hàm thuần."""
    return _gop_trang(unicodedata.normalize("NFC", ten or "")).lower()


_khoa = khoa_ten_dich_vu


def tach_ten_cu(v: str | None) -> list[str]:
    """ "A; B\\nC" → ["A", "B", "C"], bỏ rỗng và bỏ trùng (không phân biệt hoa
    thường). Hàm thuần."""
    ra: list[str] = []
    for p in _TACH.split(v or ""):
        t = _gop_trang(p)
        if t and _khoa(t) not in {_khoa(x) for x in ra}:
            ra.append(t)
    return ra


def khoa_ten_chup(ten: str | None) -> str:
    """Khoá so một tên ĐÃ CHỤP (dòng hoá đơn) với tên dịch vụ: bỏ link như lúc
    chụp (`clean_name`), rồi `khoa_ten_dich_vu`. Hàm thuần."""
    # Nhập trong hàm: cashier_board_service kéo cả quầy thu — nhập ở đầu tệp thì
    # config_service → dich_vu_ten → cashier_board_service dễ thành vòng.
    from clinicai.services.cashier_board_service import clean_name

    return _khoa(clean_name(ten))


def cac_khoa_ten(ten: str | None, ten_cu: str | None) -> set[str]:
    """Khoá của mọi tên một dịch vụ từng mang (tên hiện tại + tên cũ) — so với
    `khoa_ten_chup(tên trên phiếu cũ)`. Hàm thuần."""
    return {k for t in [ten, *tach_ten_cu(ten_cu)] if (k := khoa_ten_chup(t))}


def ten_dong_chi_dinh(
    ten_chup: str | None, ten_hien_hanh: str | None
) -> tuple[str, str | None]:
    """Một dòng chỉ định hiện tên gì: `(tên hiện, tên lúc chỉ định)`. Mọi màn hiện
    TÊN HIỆN HÀNH; tên đã chụp chỉ đi kèm "(trước đây: …)" khi nó khác — dữ liệu
    chụp giữ nguyên. Không tìm ra tên hiện hành (dịch vụ đã xoá) → tên chụp. Hàm
    thuần."""
    chup = _gop_trang(ten_chup or "")
    hien = _gop_trang(ten_hien_hanh or "")
    if not hien:
        return chup, None
    if not chup or khoa_ten_chup(chup) == khoa_ten_chup(hien):
        return hien, None
    return hien, chup


def ten_cho_man(ten_chup: str | None, ten_hien_hanh: str | None) -> dict[str, Any]:
    """`{"ten", "ten_truoc_day"}` của một dòng chỉ định — khoá màn đọc
    (`ten_dong_chi_dinh`). Hàm thuần."""
    hien, truoc = ten_dong_chi_dinh(ten_chup, ten_hien_hanh)
    return {"ten": hien, "ten_truoc_day": truoc}


async def ten_hien_hanh_theo_ma(
    conn: asyncpg.Connection, clinic_id: str, ma: Any
) -> dict[str, str]:
    """`{service_code: tên hiện hành}` của các mã cho trước. Chỉ mục duy nhất là
    (clinic_id, group, service_code) nên một mã có thể nhiều dòng (khác nhóm, đã
    tắt): chọn CỐ ĐỊNH dòng đang bật, nhóm dịch vụ trước, rồi theo id."""
    ds = sorted({str(m) for m in ma if m})
    if not ds:
        return {}
    rows = await conn.fetch(
        "SELECT DISTINCT ON (service_code) service_code, name"
        " FROM public.service_price"
        " WHERE clinic_id = $1::uuid AND service_code = ANY($2::text[])"
        " ORDER BY service_code, active DESC, (\"group\" = 'dich_vu') DESC, id",
        clinic_id,
        ds,
    )
    return {str(r["service_code"]): str(r["name"]) for r in rows}


def _ghep_ten_cu(ds: list[str]) -> str | None:
    s = "; ".join(ds)
    if len(s) > TRAN_TEN_CU:
        raise ValidationError(f"Tên cũ tối đa {TRAN_TEN_CU} ký tự.")
    return s or None


def ten_cu_sau_doi(ten_truoc: str, ten_moi: str, ten_cu: str | None) -> str | None:
    """Tên cũ sau khi đổi `ten_truoc` → `ten_moi`: thêm tên trước (nếu chưa có),
    rút tên mới ra (đổi về một tên cũ thì nó thôi là "tên cũ"). Hàm thuần."""
    ds = [t for t in tach_ten_cu(ten_cu) if _khoa(t) != _khoa(ten_moi)]
    if _khoa(ten_truoc) != _khoa(ten_moi) and _khoa(ten_truoc) not in {
        _khoa(t) for t in ds
    }:
        ds.append(_gop_trang(ten_truoc))
    return _ghep_ten_cu(ds)


def _mo_ta(v: Any) -> str | None:
    s = str(v or "").strip()
    if len(s) > TRAN_MO_TA:
        raise ValidationError(f"Mô tả tối đa {TRAN_MO_TA} ký tự.")
    return s or None


async def patch_ten(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    price_id: str,
    ten: Mapping[str, Any],
) -> dict[str, Any]:
    """Cột cần ghi khi sửa tên / tên cũ / mô tả của một dòng bảng giá (trong giao
    dịch của người gọi). `ten` chỉ chứa khoá người dùng gửi: `name`, `ten_cu`,
    `mo_ta`. Đổi tên thật (khác chữ, không chỉ hoa thường) → ghi sự kiện."""
    if not ten:
        return {}
    dong = await conn.fetchrow(
        'SELECT "group", name, ten_cu FROM public.service_price'
        " WHERE id = $1::uuid AND clinic_id = $2::uuid FOR UPDATE",
        price_id,
        identity.clinic_id,
    )
    if dong is None:
        raise NotFoundError("Không tìm thấy dòng giá")
    patch: dict[str, Any] = {}
    ten_cu = dong["ten_cu"]
    if "ten_cu" in ten:
        ten_cu = _ghep_ten_cu(tach_ten_cu(ten["ten_cu"]))
        patch["ten_cu"] = ten_cu
    if "mo_ta" in ten:
        patch["mo_ta"] = _mo_ta(ten["mo_ta"])
    # `name: null` = không đổi tên (các màn cũ gửi kèm null khi chỉ sửa giá).
    if ten.get("name") is not None:
        moi = _gop_trang(str(ten["name"]))
        if not moi:
            raise ValidationError("Tên dịch vụ không được để trống.")
        if len(moi) > TRAN_TEN:
            raise ValidationError(f"Tên dịch vụ tối đa {TRAN_TEN} ký tự.")
        truoc = str(dong["name"])
        if moi != truoc:
            await _kiem_doi_ten(
                conn,
                identity,
                price_id,
                dong["group"],
                moi,
                [truoc, *tach_ten_cu(ten_cu)],
            )
            patch["name"] = moi
            if _khoa(moi) != _khoa(truoc):
                patch["ten_cu"] = ten_cu_sau_doi(truoc, moi, ten_cu)
                await record_event(
                    conn,
                    event_type="price.service_renamed",
                    aggregate_type="service_price",
                    aggregate_id=price_id,
                    identity=identity,
                    origin="api:config",
                    payload={"ten_truoc": truoc, "ten_moi": moi},
                )
    return patch


async def _kiem_doi_ten(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    price_id: str,
    nhom: str,
    moi: str,
    da_mang: list[str],
) -> None:
    # Giá thuốc ở Bảng giá đồng bộ sang danh mục thuốc THEO TÊN
    # (`PriceListService._dong_bo_gia_danh_muc_thuoc`) — đổi tên ở đây là lệch giá.
    if nhom == "thuoc":
        raise ValidationError("Tên thuốc sửa ở Kho thuốc, không sửa ở Bảng giá.")
    # Về lại tên chính nó từng mang = hoàn tác: cho qua kể cả khi dữ liệu cũ đã
    # có dòng khác trùng tên đó (trùng có từ trước, không do lần đổi này).
    if _khoa(moi) in {_khoa(t) for t in da_mang}:
        return
    trung = await conn.fetchval(
        "SELECT name FROM public.service_price WHERE clinic_id = $1::uuid"
        ' AND "group" = $2 AND id <> $3::uuid'
        " AND public.khoa_ten_dich_vu(name) = public.khoa_ten_dich_vu($4) LIMIT 1",
        identity.clinic_id,
        nhom,
        price_id,
        moi,
    )
    if trung is not None:
        raise ConflictError(
            f"Đã có dịch vụ tên “{trung}” — đặt tên khác để khỏi nhầm khi chỉ định."
        )
