"""Cách dùng + liều × số ngày — phần đọc/ghi DB (luật thuần ở `cach_dung.py`).

- `chuan_hoa_don` / `chuan_hoa_dong`: đường LƯU đơn ở bàn khám. Liều 1 ngày × số ngày
  → số lượng do MÁY tính (Tuyền 03/12, `docs/KE-HOACH-DON-THUOC-LIEU-NGAY.md` việc 2),
  ghi vào `quantity` như cũ (quầy, bản in, báo cáo đọc cột này). Dòng có cấu trúc
  cách dùng → câu do máy sinh, bản chụp ghi vào `prescription.cach_dung_ct`.
- `doc_mac_dinh` / `luu_mac_dinh`: mặc định ở danh mục + "1 [đơn vị kho] có bao nhiêu
  [viên]" (Kho thuốc › Danh mục › Sửa).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Any

import asyncpg

from clinicai.api.exceptions import ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.services.don_vi_thuoc import BangDonVi, chuan, doc_bang, so_dep
from clinicai.services.thuoc.cach_dung import (
    LIEU_NGAY_TOI_DA,
    LY_DO_NGOAI_DANH_MUC,
    SO_NGAY_TOI_DA,
    CachDung,
    cau_cach_dung,
    cau_so_luong,
    chu_o_so,
    chua_chon_khoang,
    doc_ct,
    doc_lieu_ngay,
    doc_so_ngay_dung,
    lieu_ngay,
    moc_chu_ky,
    so_luong_theo_lieu,
)

NOI = " — "

#: Tên đơn vị mẹ ghi kèm số con: "hộp 60 viên" = hộp (mẹ) chứa 60 viên (con).
_ME_CO_SO_CON = re.compile(r"^\S+\s+(\d+(?:[.,]\d+)?)\s+(\S+)$")


def so_con_trong_ten(don_vi: str, don_vi_lieu: str) -> Fraction | None:
    """ "hộp 60 viên" + liều tính theo "viên" → 60 (Tuyền 26/11: tên hiện số con cho
    người dùng biết). Đơn vị con trong tên phải trùng đơn vị liều, không thì None."""
    m = _ME_CO_SO_CON.match(" ".join(don_vi.split()))
    if not m or chuan(m[2]) != chuan(don_vi_lieu):
        return None
    so = Fraction(m[1].replace(",", "."))
    return so if so > 0 else None


def lieu_moi_don_vi_kho(ct: CachDung, goc: str, so_lieu: Any) -> Fraction | None:
    """1 đơn vị kho = bao nhiêu đơn vị liều. Cùng tên ("viên"/"viên") = 1; khác thì lấy
    số kho khai ở danh mục (`so_lieu_moi_don_vi_goc`); chưa khai thì đọc số con ghi
    trong tên đơn vị ("hộp 60 viên"). Không đoán từ tên thuốc."""
    if chuan(goc) and chuan(goc) == chuan(ct.don_vi_lieu):
        return Fraction(1)
    if so_lieu is not None:
        return Fraction(str(so_lieu))
    return so_con_trong_ten(goc, ct.don_vi_lieu)


@dataclass(frozen=True)
class DonViLieu:
    """Liều bác sĩ khai theo `lieu`; số lượng ghi theo `ban`; 1 `ban` = N `lieu`."""

    lieu: str
    ban: str
    lieu_moi_ban: Fraction


def don_vi_lieu(bang: BangDonVi, don_vi_con: Any, so_con: Any) -> DonViLieu:
    """Đơn vị liều của một thuốc. Thuần.

    Số lượng ghi theo đơn vị NHỎ NHẤT quầy bán được (gốc + đơn vị đang bán có giá —
    `BangDonVi.lua_chon`), nên quầy bán đúng số ấy. Danh mục khai đơn vị con ("1 hộp =
    15 viên") mà quầy chưa bán lẻ đơn vị con → liều theo viên, số lượng làm tròn LÊN số
    hộp (không ghi "20 viên" cho thuốc quầy không bán được viên)."""
    chon = bang.lua_chon()
    nho = min(chon, key=lambda x: Decimal(x["he_so"])) if chon else None
    ban = str(nho["don_vi"]) if nho else bang.goc
    con = " ".join(str(don_vi_con or "").split())
    so = Decimal(str(so_con)) if so_con is not None else Decimal(0)
    if nho and con and so > 0 and bang.he_so(con) is None:
        return DonViLieu(con, ban, Fraction(so) * Fraction(str(nho["he_so"])))
    return DonViLieu(ban, ban, Fraction(1))


async def doc_don_vi_lieu(
    conn: asyncpg.Connection, clinic_id: str, thuoc_ids: list[str]
) -> dict[str, DonViLieu]:
    """`don_vi_lieu` của nhiều thuốc — ba câu SQL cho cả danh sách."""
    bang = await doc_bang(conn, clinic_id, thuoc_ids)
    if not bang:
        return {}
    con = {
        r["id"]: r
        for r in await conn.fetch(
            "SELECT id::text, don_vi_con, so_lieu_moi_don_vi_goc AS so_con"
            " FROM public.drug_catalog"
            " WHERE clinic_id = $1::uuid AND id = ANY($2::uuid[])",
            clinic_id,
            sorted(bang),
        )
    }
    return {
        ma: don_vi_lieu(
            b,
            con[ma]["don_vi_con"] if ma in con else None,
            con[ma]["so_con"] if ma in con else None,
        )
        for ma, b in bang.items()
    }


def _cau_may_sinh(d: dict[str, Any]) -> dict[str, Any]:
    """Dòng có cấu trúc (không phải "chỉ chữ") → chữ cách dùng do máy sinh.

    `dosage` = "<đường dùng> — <câu>" như cũ (bản in, quầy, đơn quốc gia đọc chữ này).
    Dòng không gửi cấu trúc (màn bàn khám, quầy) đi nguyên như trước."""
    ct = d.get("cach_dung_ct")
    if isinstance(ct, dict):
        ct = CachDung.model_validate(ct)
    if not isinstance(ct, CachDung):
        return {**d, "cach_dung_ct": None}
    out = {**d, "cach_dung_ct": ct.model_dump(mode="json")}
    if ct.kieu == "chu":
        return out
    if not d.get("drug_catalog_id"):
        raise ValidationError(LY_DO_NGOAI_DANH_MUC)
    # Chưa điền đủ: vẫn lưu (màn tự lưu khi gõ — chặn thì mất cả đơn nháp), giữ chữ
    # bác sĩ đã gõ, không sinh câu thiếu đè lên.
    if (
        chua_chon_khoang(ct)
        or lieu_ngay(ct) is None
        or (ct.kieu == "chu_ky" and moc_chu_ky(ct) is None)
        or not ct.don_vi_lieu.strip()
    ):
        return out
    duong = str(d.get("duong_dung") or "").strip()
    out["dosage"] = NOI.join(x for x in (duong, cau_cach_dung(ct)) if x)
    return out


def chuan_hoa_dong(d: dict[str, Any], dvl: DonViLieu | None = None) -> dict[str, Any]:
    """Đường LƯU một dòng: câu máy sinh + liều × số ngày → số lượng.

    Để trống liều hoặc số ngày (thuốc bôi / gel / xịt) → số lượng bác sĩ gõ đi nguyên
    như trước. Ô có chữ mà không đọc ra số hợp lệ → 422 câu tiếng Việt (không lưu
    im một con số khác chữ bác sĩ thấy trên màn). `dvl` None = không tính (thuốc
    ngoài danh mục)."""
    out = _cau_may_sinh(d)
    ten = str(d.get("drug_name") or "thuốc").strip()
    lieu_chu, ngay_chu = chu_o_so(d.get("lieu_ngay")), chu_o_so(d.get("so_ngay"))
    lieu, so_ngay = doc_lieu_ngay(lieu_chu), doc_so_ngay_dung(ngay_chu)
    if lieu_chu and lieu is None:
        raise ValidationError(
            f"“{ten}”: Liều dùng là số thuốc uống 1 ngày — nhập số lớn hơn 0, tối đa "
            f"{so_dep(LIEU_NGAY_TOI_DA)}, nhiều nhất 3 số lẻ (vd 2 hoặc 0,5)."
        )
    if ngay_chu and so_ngay is None:
        raise ValidationError(
            f"“{ten}”: Số ngày phải là số nguyên từ 1 đến {SO_NGAY_TOI_DA}."
        )
    out["lieu_ngay"], out["so_ngay"] = lieu, so_ngay
    if lieu is not None and so_ngay is not None and dvl is not None:
        n = so_luong_theo_lieu(lieu, so_ngay, dvl.lieu_moi_ban)
        out["quantity"] = f"{n} {dvl.ban}".strip()
    return out


async def chuan_hoa_don(
    conn: asyncpg.Connection, clinic_id: str, dong: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Một dòng gọi từ `phieu_kham_service.luu_don_thuoc`: đọc đơn vị liều của các
    thuốc có khai liều rồi chuẩn hoá từng dòng."""
    ids = [
        str(d["drug_catalog_id"])
        for d in dong
        if d.get("drug_catalog_id") and chu_o_so(d.get("lieu_ngay"))
    ]
    dvl = await doc_don_vi_lieu(conn, clinic_id, ids) if ids else {}
    return [chuan_hoa_dong(d, dvl.get(str(d.get("drug_catalog_id")))) for d in dong]


def cach_tinh_dong(d: Mapping[str, Any], dvl: DonViLieu | None) -> str | None:
    """Câu "2 viên × 30 ngày = 60 viên → 1 hộp (…)" của một dòng ĐÃ LƯU (bàn khám,
    quầy). Số đang lưu khác phép tính (danh mục đổi số con sau khi kê, quầy gõ thẳng
    số) → None: không giải thích một con số khác số đang hiện. Ô rác → None."""
    if dvl is None:
        return None
    kq = cau_so_luong(
        doc_lieu_ngay(chu_o_so(d.get("lieu_ngay"))),
        doc_so_ngay_dung(chu_o_so(d.get("so_ngay"))),
        dvl.lieu,
        dvl.ban,
        dvl.lieu_moi_ban,
    )
    luu = chuan(str(d.get("quantity") or ""))
    if kq is None or luu != chuan(f"{kq[0]} {dvl.ban}"):
        return None
    return kq[1]


async def gan_cach_tinh(
    pool: asyncpg.Pool, clinic_id: str, dong: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Đơn bàn khám (`PhieuKhamService.doc_don_thuoc`) + `so_luong_cach_tinh`."""
    ids = [str(d["drug_catalog_id"]) for d in dong if d.get("drug_catalog_id")]
    dvl: dict[str, DonViLieu] = {}
    if ids and any(d.get("lieu_ngay") for d in dong):
        async with pool.acquire() as conn:
            dvl = await doc_don_vi_lieu(conn, clinic_id, ids)
    for d in dong:
        x = dvl.get(str(d.get("drug_catalog_id") or ""))
        d["so_luong_cach_tinh"] = cach_tinh_dong(d, x)
    return dong


def lieu_cot(item: dict[str, Any]) -> tuple[Decimal | None, int | None]:
    """Hai cột `prescription.lieu_ngay`, `so_ngay` của một dòng (chuẩn hoá / đọc DB)."""
    return item.get("lieu_ngay"), item.get("so_ngay")


def lieu_ra(r: Any) -> dict[str, Any]:
    """Liều + số ngày đã lưu → chữ cho màn ("2", "0.5"), số ngày nguyên."""
    lieu = r["lieu_ngay"]
    return {
        "lieu_ngay": so_dep(Decimal(lieu)) if lieu is not None else None,
        "so_ngay": r["so_ngay"],
    }


def ct_ra(v: Any) -> dict[str, Any] | None:
    """jsonb đã lưu → dict trả cho màn (hỏng/rỗng → None)."""
    ct = doc_ct(v)
    return ct.model_dump(mode="json") if ct else None


def ct_json(item: dict[str, Any]) -> str | None:
    """Bản chụp cấu trúc của một dòng đơn để ghi cột jsonb (None = không có)."""
    ct = item.get("cach_dung_ct")
    return json.dumps(ct, ensure_ascii=False) if isinstance(ct, dict) else None


async def gan_mac_dinh_ke_don(
    conn: asyncpg.Connection, clinic_id: str, mau: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Ô chọn thuốc ở màn kê: gắn cách dùng mặc định có cấu trúc của danh mục."""
    ids = sorted({str(m["drug_catalog_id"]) for m in mau if m.get("drug_catalog_id")})
    rows = await conn.fetch(
        "SELECT id::text, cach_dung_ct FROM public.drug_catalog"
        " WHERE clinic_id = $1::uuid AND id = ANY($2::uuid[])"
        "   AND cach_dung_ct IS NOT NULL",
        clinic_id,
        ids,
    )
    ct = {r["id"]: doc_ct(r["cach_dung_ct"]) for r in rows}
    for m in mau:
        c = ct.get(str(m.get("drug_catalog_id") or ""))
        m["cach_dung_ct"] = c.model_dump(mode="json") if c else None
    return mau


async def doc_mac_dinh(
    pool: asyncpg.Pool, *, identity: StaffIdentity, thuoc_id: str
) -> dict[str, Any]:
    async with pool.acquire() as conn:
        r = await conn.fetchrow(
            "SELECT id::text, name_raw, don_vi_ban, cach_dung, cach_dung_ct,"
            "       so_lieu_moi_don_vi_goc"
            "  FROM public.drug_catalog WHERE clinic_id = $1::uuid AND id = $2::uuid",
            identity.clinic_id,
            thuoc_id,
        )
    if r is None:
        raise ValidationError("Không tìm thấy thuốc trong danh mục.")
    ct = doc_ct(r["cach_dung_ct"])
    goc = (r["don_vi_ban"] or "").strip()
    return {
        "id": r["id"],
        "don_vi_goc": goc,
        # Kho đếm đúng đơn vị liều ("viên"/"viên") thì không cần khai — là 1.
        "can_khai_so_lieu": lieu_moi_don_vi_kho(ct or CachDung(), goc, None) is None,
        "cach_dung": r["cach_dung"] or "",
        "ct": ct,
        "so_lieu_moi_don_vi_goc": r["so_lieu_moi_don_vi_goc"],
        "cau": cau_cach_dung(ct, r["cach_dung"] or "") if ct else None,
    }


async def luu_mac_dinh(
    pool: asyncpg.Pool,
    *,
    identity: StaffIdentity,
    thuoc_id: str,
    ct: CachDung | None,
    so_lieu: Any,
) -> dict[str, Any]:
    """Ghi mặc định (không đụng chữ `cach_dung` cũ). Có nhật ký: trước / sau."""
    from clinicai.services.pharmacy_service import ghi_nhat_ky

    async with pool.acquire() as conn, conn.transaction():
        cu = await conn.fetchrow(
            "SELECT cach_dung_ct::text AS ct, so_lieu_moi_don_vi_goc AS so"
            "  FROM public.drug_catalog WHERE clinic_id = $1::uuid AND id = $2::uuid"
            "   FOR UPDATE",
            identity.clinic_id,
            thuoc_id,
        )
        if cu is None:
            raise ValidationError("Không tìm thấy thuốc trong danh mục.")
        moi = json.dumps(ct.model_dump(mode="json"), ensure_ascii=False) if ct else None
        await conn.execute(
            "UPDATE public.drug_catalog SET cach_dung_ct = $3::jsonb,"
            " so_lieu_moi_don_vi_goc = $4"
            " WHERE clinic_id = $1::uuid AND id = $2::uuid",
            identity.clinic_id,
            thuoc_id,
            moi,
            so_lieu,
        )
        await ghi_nhat_ky(
            conn,
            identity=identity,
            event_type="pharmacy.drug_usage_set",
            aggregate_type="drug_catalog",
            aggregate_id=thuoc_id,
            payload={
                "truoc": {
                    "ct": json.loads(cu["ct"]) if cu["ct"] else None,
                    "so_lieu": str(cu["so"]) if cu["so"] is not None else None,
                },
                "sau": {
                    "ct": json.loads(moi) if moi else None,
                    "so_lieu": str(so_lieu) if so_lieu is not None else None,
                },
            },
        )
    return await doc_mac_dinh(pool, identity=identity, thuoc_id=thuoc_id)


__all__ = [
    "DonViLieu",
    "cach_tinh_dong",
    "chuan_hoa_don",
    "chuan_hoa_dong",
    "ct_json",
    "doc_don_vi_lieu",
    "doc_mac_dinh",
    "don_vi_lieu",
    "gan_cach_tinh",
    "gan_mac_dinh_ke_don",
    "lieu_cot",
    "lieu_moi_don_vi_kho",
    "lieu_ra",
    "luu_mac_dinh",
]
