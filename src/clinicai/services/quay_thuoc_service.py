"""Quầy thuốc chỉnh ĐƠN BÁN trước khi thu tiền (Tuyền 24/09/2026): lấy thêm thuốc,
số lượng, bỏ tick thuốc khách không lấy — mọi thay đổi có lịch sử + sự kiện.
Hai loại dòng (cột ``prescription.nguon``):
  * BAC_SI — bác sĩ kê. Quầy bỏ tick / tích lại / đặt SỐ LƯỢNG tuỳ ý (C19: tăng hay
    giảm, không còn "trần số kê" của C2), sửa LIỀU × SỐ NGÀY (`thuoc/lieu_quay`; gõ
    thẳng số lượng thì bỏ liều). Cách dùng là quyết định chuyên môn: chỉ xem.
  * QUAY — quầy thêm lúc bán ("lấy thêm thuốc"): sửa được số lượng, cách dùng,
    lưu ý. Không nằm trong đơn bác sĩ (phiếu khám / đính chính / ký bỏ qua).

SỐ LƯỢNG BÁC SĨ QUÊN (C14, 01/10/2026): quầy ĐIỀN ngay lúc thu, không "chờ bác sĩ";
dấu người + lúc điền nằm trên chính dòng đơn (``so_luong_dien_boi/_luc``) để màn kê
đơn hiện "SL do thu ngân điền".

SỐ LƯỢNG TUỲ Ý (C19, Tuyền 02/10/2026): dòng bác sĩ ĐÃ ghi số, quầy cũng đặt được
BẤT KỲ số dương nào (tăng hay giảm) — số bác sĩ kê gốc giữ ở ``so_luong_ke_goc`` và
sự kiện ghi số cũ → mới (``SUA_SO_LUONG``); màn kê đơn hiện "SL do thu ngân sửa".
Chặn thật chỉ còn: số < số kho đã giao / đã chọn lô, đã chốt / đã thu tiền.

KHÔNG GỠ DÒNG NÀO. "Bỏ" = bỏ tick (số mua 0): dòng còn nguyên, tích lại được, và
lúc thu tiền trở thành sự kiện ``medicine.declined`` ở bản thanh toán cuối. Mọi
thay đổi ghi nhật ký (event_log) + phát ``medicine.counter_changed``.

Khoá visit → prescription. Thu tiền thuốc rồi thì khoá — huỷ phiếu thu rồi mới chỉnh.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal, InvalidOperation
from typing import Any

import asyncpg

from clinicai.api.exceptions import ConflictError, NotFoundError, ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.events.catalogue import ThuocQuayDaChinh
from clinicai.events.emit import emit_event, nguoi
from clinicai.permissions.can import doi_quyen
from clinicai.services.audit import record_event
from clinicai.services.don_vi_thuoc import BangDonVi, chuan, doc_bang
from clinicai.services.payment_access_service import head_money_grant
from clinicai.services.pharmacy_service import PharmacyService
from clinicai.services.thuoc.cach_dung_db import lieu_ra
from clinicai.services.thuoc.gia_dong import don_vi_ke_mac_dinh, dong_chan, gia_cac_dong
from clinicai.services.thuoc.hoa_don_thuoc import chan_tich_dong_het_hang
from clinicai.services.thuoc.ke_con_hang import chan_ke_dong_quay

QUYEN = "payment.medicine.collect"
BAC_SI = "BAC_SI"
QUAY = "QUAY"


def _chu(v: Any, toi_da: int = 500) -> str | None:
    s = " ".join(str(v or "").split())[:toi_da]
    return s or None


def _so(v: Any) -> Decimal:
    try:
        d = Decimal(str(v).replace(",", "."))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError("Số lượng phải là một con số.") from exc
    if not d.is_finite() or d <= 0:
        raise ValidationError("Số lượng phải lớn hơn 0.")
    if d > Decimal(100_000):
        raise ValidationError("Số lượng phải nhỏ hơn 100.000 — kiểm tra lại số vừa gõ.")
    return d


def _chuoi_so(d: Decimal) -> str:
    return format(d.normalize(), "f")


class QuayThuocService:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    # ── Đọc ────────────────────────────────────────────────────────────────
    async def doc(self, *, visit_id: str, identity: StaffIdentity) -> dict[str, Any]:
        async with self._pool.acquire() as conn:
            if not head_money_grant(identity, "thuoc", visit_id):
                await doi_quyen(
                    conn, identity, QUYEN, cau="Bạn chưa được thu tiền thuốc."
                )
            rows = await conn.fetch(
                """
                SELECT r.id::text AS id, r.nguon, r.drug_name_raw AS ten,
                       r.drug_catalog_id::text AS drug_catalog_id, r.quantity,
                       r.quantity_num, r.unit, r.purchased_qty, r.dispensed_qty,
                       r.dosage_instructions, r.caution, r.refusal_reason,
                       r.closed_at IS NOT NULL AS da_chot,
                       c.unit_price AS gia_danh_muc, c.name_base, c.name_raw,
                       r.so_luong_dien_luc, r.so_luong_ke_goc, r.lieu_ngay,
                       r.so_ngay, sd.full_name AS nguoi_dien
                  FROM prescription r
                  LEFT JOIN staff sd ON sd.id = r.so_luong_dien_boi
                  LEFT JOIN drug_catalog c
                    ON c.id = r.drug_catalog_id AND c.clinic_id = r.clinic_id
                 WHERE r.clinic_id = $1::uuid AND r.visit_id = $2::uuid
                   AND r.removed_at IS NULL
                 ORDER BY (r.nguon = 'QUAY'), r.created_at, r.id
                """,
                identity.clinic_id,
                visit_id,
            )
            da_thu = await PharmacyService._da_thu_tien_thuoc(conn, identity, visit_id)
            bang = await doc_bang(
                conn, identity.clinic_id, [r["drug_catalog_id"] for r in rows]
            )
            # Cùng MỘT hàm giá với hoá đơn (`thuoc.gia_dong`, `hoa_don_thuoc_lo`).
            gia_dong = await gia_cac_dong(conn, identity.clinic_id, rows)
        dong = []
        for r, theo_dv in zip(rows, gia_dong, strict=True):
            mua = r["purchased_qty"]
            b = bang.get(r["drug_catalog_id"] or "", BangDonVi())
            gia = theo_dv.don_gia
            dong.append(
                {
                    "id": r["id"],
                    "nguon": r["nguon"],
                    "ten": r["ten"],
                    "drug_catalog_id": r["drug_catalog_id"],
                    "quantity": r["quantity"],
                    "so_ke": _chuoi_so(r["quantity_num"])
                    if r["quantity_num"]
                    else None,
                    "so_mua": _chuoi_so(mua) if mua is not None else None,
                    "don_vi": r["unit"],
                    "cach_dung": r["dosage_instructions"],
                    "luu_y": r["caution"],
                    # Tích = khách lấy: không từ chối, không chốt 0.
                    "mua": r["refusal_reason"] is None and (mua is None or mua > 0),
                    "da_chot": bool(r["da_chot"]),
                    "da_giao": _chuoi_so(r["dispensed_qty"] or Decimal(0)),
                    "gia": dong_chan(gia),
                    # Thành tiền do máy chủ tính, cùng phép với hoá đơn; màn chỉ vẽ.
                    "thanh_tien": dong_chan(
                        theo_dv.thanh_tien(r["quantity_num"] if mua is None else mua)
                    ),
                    "gia_goi_y_con": theo_dv.gia_goi_y_con,
                    # Đơn vị chọn được (gốc trước) + vì sao đơn vị đang chọn chưa ổn.
                    "don_vi_chon": b.lua_chon(),
                    "van_de_don_vi": theo_dv.van_de or theo_dv.canh_bao,
                    "chua_khai_don_vi": bool(r["drug_catalog_id"]) and not b.co_goc,
                    # Bác sĩ để trống số lượng → quầy PHẢI điền mới thu được.
                    "thieu_so_luong": r["quantity_num"] is None,
                    "so_luong_do_thu_ngan": r["so_luong_dien_luc"] is not None,
                    "so_ke_goc": r["so_luong_ke_goc"],
                    "nguoi_dien": r["nguoi_dien"],
                    "dien_luc": r["so_luong_dien_luc"].isoformat()
                    if r["so_luong_dien_luc"]
                    else None,
                    "don_vi_goi_y": b.don_vi_ke or None,  # trống = đơn vị mẹ / gốc
                    **lieu_ra(r),  # liều × số ngày — quầy sửa được (`thuoc/lieu_quay`)
                }
            )
        return {"visit_id": visit_id, "da_thu": da_thu, "dong": dong}

    # ── Ghi ────────────────────────────────────────────────────────────────
    async def _ghi_su_kien(
        self,
        conn: asyncpg.Connection,
        identity: StaffIdentity,
        *,
        visit_id: str,
        prescription_id: str,
        hanh_dong: str,
        nguon: str,
        so_luong: str | None = None,
        so_luong_cu: str | None = None,
        ten_thuoc: str | None = None,
    ) -> None:
        await record_event(
            conn,
            event_type="pharmacy.counter_changed",
            aggregate_type="prescription",
            aggregate_id=prescription_id,
            identity=identity,
            origin="api:quay-thuoc",
            payload={
                "visit_id": visit_id,
                "hanh_dong": hanh_dong,
                "nguon": nguon,
                "so_luong": so_luong,
                # Nhật ký vận hành: tên thuốc để đối chiếu ai sửa dòng nào, từ số nào.
                "so_luong_cu": so_luong_cu,
                "ten_thuoc": ten_thuoc,
            },
        )
        await emit_event(
            conn,
            ten="medicine.counter_changed",
            clinic_id=identity.clinic_id,
            aggregate_id=visit_id,
            payload=ThuocQuayDaChinh(
                visit_id=visit_id,
                prescription_id=prescription_id,
                hanh_dong=hanh_dong,
                nguon=nguon,
                so_luong=so_luong,
                so_luong_cu=so_luong_cu,
            ),
            boi=nguoi(identity),
            correlation_id=visit_id,
        )

    async def _khoa_dong(
        self, conn: asyncpg.Connection, identity: StaffIdentity, prescription_id: str
    ) -> dict[str, Any]:
        # visit → prescription; từ chối nếu dòng đã chốt / tiền thuốc đã thu.
        don = await PharmacyService._khoa_dong_chua_thu(conn, identity, prescription_id)
        if not head_money_grant(identity, "thuoc", str(don["visit_id"])):
            await doi_quyen(conn, identity, QUYEN, cau="Bạn chưa được thu tiền thuốc.")
        r = await conn.fetchrow(
            "SELECT nguon, refusal_reason, so_luong_dien_boi, drug_name_raw, quantity,"
            "       so_luong_ke_goc,"
            "       public.prescription_muc_dau_vet(id, clinic_id) AS muc"
            "  FROM prescription"
            " WHERE id = $1::uuid AND clinic_id = $2::uuid AND removed_at IS NULL",
            prescription_id,
            identity.clinic_id,
        )
        if r is None:
            raise ConflictError("Dòng thuốc vừa thay đổi — tải lại rồi thử lại.")
        return {
            **dict(don),
            "nguon": r["nguon"],
            "refusal_reason": r["refusal_reason"],
            "so_luong_dien_boi": r["so_luong_dien_boi"],
            "quantity": r["quantity"],
            "so_luong_ke_goc": r["so_luong_ke_goc"],
            "drug_name_raw": r["drug_name_raw"],
            "muc": r["muc"],
        }

    async def chon(
        self, *, prescription_id: str, mua: bool, identity: StaffIdentity
    ) -> dict[str, Any]:
        """Tích (khách lấy) / bỏ tick (khách không lấy). Bỏ tick = số mua 0.

        Dòng bác sĩ kê thiếu số lượng vẫn bỏ tick được (16/11): khách không lấy thì
        không cần số — số mua 0 là đủ để dòng rời hoá đơn. Tích lại thì dòng về đúng
        trạng thái "chưa có số lượng" (số mua NULL)."""
        async with self._pool.acquire() as conn, conn.transaction():
            don = await self._khoa_dong(conn, identity, prescription_id)
            if don["refusal_reason"] is not None:
                raise ConflictError(
                    "Dòng này nhà thuốc đã ghi 'khách không lấy' (đã chốt) — "
                    "không tích lại ở quầy được."
                )
            if not mua:
                da_giao = Decimal(str(don["dispensed_qty"] or 0))
                da_phan = await PharmacyService._da_phan_lo(
                    conn, identity, prescription_id
                )
                if da_giao > 0 or da_phan > 0:
                    raise ConflictError(
                        "Kho đã chọn lô / giao thuốc dòng này — nhờ kho bỏ lô trước."
                    )
            await conn.execute(
                "UPDATE prescription SET purchased_qty = $3, updated_at = now()"
                " WHERE id = $1::uuid AND clinic_id = $2::uuid",
                prescription_id,
                identity.clinic_id,
                None if mua else Decimal(0),
            )
            if mua:  # dòng hết hẳn: hoá đơn khoá → không tích lại được (03/12)
                await chan_tich_dong_het_hang(
                    conn, identity.clinic_id, str(don["visit_id"]), prescription_id
                )
            await self._ghi_su_kien(
                conn,
                identity,
                visit_id=str(don["visit_id"]),
                prescription_id=prescription_id,
                hanh_dong="CHON_LAI" if mua else "BO_CHON",
                nguon=don["nguon"],
            )
        return {"ok": True, "prescription_id": prescription_id, "mua": mua}

    async def doi_so_luong(
        self, *, prescription_id: str, so_luong: Any, identity: StaffIdentity
    ) -> dict[str, Any]:
        """Đặt số lượng TUỲ Ý (tăng / giảm) cho dòng đơn.

        Dòng bác sĩ kê (trống hoặc đã ghi số): ghi thẳng số mới + người + lúc,
        giữ số bác sĩ kê gốc (``DIEN_SO_LUONG`` khi bác sĩ để trống,
        ``SUA_SO_LUONG`` khi bác sĩ đã ghi). Dòng quầy thêm: đổi chính số lượng.
        """
        so = _so(so_luong)
        async with self._pool.acquire() as conn, conn.transaction():
            don = await self._khoa_dong(conn, identity, prescription_id)
            hanh_dong = "SO_LUONG"
            so_cu: str | None = None
            if don["nguon"] == BAC_SI:
                if don["quantity_num"] is not None:
                    so_cu = _chuoi_so(Decimal(str(don["quantity_num"])))
                hanh_dong = (
                    "DIEN_SO_LUONG"
                    if don["quantity_num"] is None
                    or (
                        don["so_luong_ke_goc"] is None
                        and don["so_luong_dien_boi"] is not None
                    )
                    else "SUA_SO_LUONG"
                )
                if (
                    so_cu is not None
                    and so == Decimal(so_cu)
                    and don["purchased_qty"] is None
                ):
                    return {  # không đổi gì — không ghi vết giả
                        "ok": True,
                        "prescription_id": prescription_id,
                        "so_luong": _chuoi_so(so),
                    }
                if so < await PharmacyService._da_phan_lo(
                    conn, identity, prescription_id
                ):
                    raise ValidationError(
                        "Kho đã chọn lô nhiều hơn — nhờ kho bỏ bớt lô."
                    )
                await self._dien_so_luong(conn, identity, prescription_id, don, so)
            else:
                if so < Decimal(str(don["dispensed_qty"] or 0)):
                    raise ValidationError("Số lượng không nhỏ hơn số kho đã giao.")
                don_vi = (don["unit"] or "").strip()
                chu = f"{_chuoi_so(so)} {don_vi}".strip()
                await conn.execute(
                    # Dấu `so_luong_dien_*` đi cổng "quầy đặt số": dòng từng thu rồi
                    # hoàn tác vẫn sửa được, trigger không còn chặn thành lỗi 500.
                    "UPDATE prescription SET quantity = $3,"
                    " quantity_num = public.so_luong_tu_van_ban($3),"
                    " unit = public.don_vi_tu_van_ban($3),"
                    " so_luong_dien_boi = $4::uuid, so_luong_dien_luc = now(),"
                    " purchased_qty = NULL, updated_at = now()"
                    " WHERE id = $1::uuid AND clinic_id = $2::uuid",
                    prescription_id,
                    identity.clinic_id,
                    chu,
                    identity.staff_id,
                )
            await self._ghi_su_kien(
                conn,
                identity,
                visit_id=str(don["visit_id"]),
                prescription_id=prescription_id,
                hanh_dong=hanh_dong,
                nguon=don["nguon"],
                so_luong=_chuoi_so(so),
                so_luong_cu=so_cu,
                ten_thuoc=don["drug_name_raw"],
            )
        return {
            "ok": True,
            "prescription_id": prescription_id,
            "so_luong": _chuoi_so(so),
        }

    async def doi_don_vi(
        self, *, prescription_id: str, don_vi: Any, identity: StaffIdentity
    ) -> dict[str, Any]:
        """Đổi đơn vị bán của dòng trước khi thu; tiền đổi theo giá đơn vị đó (hoá đơn
        tính lại, `revision` đổi nên lần thu đang mở màn cũ bị từ chối).

        Đổi lên đơn vị lớn mà chia hết thì giữ đúng lượng thuốc: 30 gói → 1 hộp, không
        thành 30 hộp. Còn lại giữ nguyên SỐ: 1 gói → 1 hộp, số gõ lại ở ô Số lượng —
        tự làm tròn là đoán ý khách. Gõ tay đơn vị chưa khai vẫn được (chữ giữ nguyên,
        tính giá gốc, quầy thấy cảnh báo). Đơn vị đã tắt bán thì không chọn mới được."""
        chu = _chu(don_vi, 50)
        if not chu:
            raise ValidationError("Chọn đơn vị bán.")
        async with self._pool.acquire() as conn, conn.transaction():
            don = await self._khoa_dong(conn, identity, prescription_id)
            thuoc = don["drug_catalog_id"]
            if not thuoc:
                raise ValidationError("Xác định thuốc kho trước khi đổi đơn vị.")
            if don["refusal_reason"] is not None:
                raise ConflictError(
                    "Dòng này đã ghi 'khách không lấy' — không đổi được."
                )
            if Decimal(str(don["dispensed_qty"] or 0)) > 0:
                raise ConflictError("Dòng đã giao thuốc — không đổi đơn vị được.")
            if await PharmacyService._da_phan_lo(conn, identity, prescription_id):
                raise ConflictError("Dòng đã chọn lô — nhờ kho bỏ lô rồi đổi đơn vị.")
            so = don["quantity_num"]
            if so is None:
                raise ValidationError(
                    "Nhập số lượng của dòng trước, rồi mới đổi đơn vị."
                )
            b = (await doc_bang(conn, identity.clinic_id, [str(thuoc)])).get(
                str(thuoc), BangDonVi()
            )
            moi = b.nhan_ra(chu) or chu
            if chuan(moi) == chuan(don["unit"]):
                return {"ok": True, "prescription_id": prescription_id, "don_vi": moi}
            d = b.dong.get(chuan(moi))
            if d is not None and not d.dang_ban:
                raise ValidationError(
                    f"Đơn vị “{moi}” đã tắt bán — bật lại ở Danh mục kho hoặc chọn "
                    "đơn vị khác."
                )
            so_cu = Decimal(str(so))
            cu = b.don_vi_dong(don["unit"])
            so_dec = so_cu
            hs_cu, hs_moi = b.he_so(cu), b.he_so(moi)
            if hs_cu and hs_moi and hs_moi > hs_cu:
                chia = so_cu * hs_cu / hs_moi
                if chia == chia.to_integral_value():
                    so_dec = chia
            if don["nguon"] == BAC_SI:
                await self._dien_so_luong(
                    conn, identity, prescription_id, {**don, "unit": moi}, so_dec
                )
            else:
                chu_sl = f"{_chuoi_so(so_dec)} {moi}"
                await conn.execute(
                    "UPDATE prescription SET quantity = $3, unit = $4,"
                    " quantity_num = $5,"
                    " so_luong_dien_boi = $6::uuid, so_luong_dien_luc = now(),"
                    " purchased_qty = CASE WHEN purchased_qty = 0 THEN 0 ELSE NULL END,"
                    " updated_at = now()"
                    " WHERE id = $1::uuid AND clinic_id = $2::uuid",
                    prescription_id,
                    identity.clinic_id,
                    chu_sl,
                    moi,
                    so_dec,
                    identity.staff_id,
                )
            await self._ghi_su_kien(
                conn,
                identity,
                visit_id=str(don["visit_id"]),
                prescription_id=prescription_id,
                hanh_dong="DOI_DON_VI",
                nguon=don["nguon"],
                so_luong=f"{_chuoi_so(so_dec)} {moi}",
                so_luong_cu=f"{_chuoi_so(so_cu)} {cu}".strip(),
                ten_thuoc=don["drug_name_raw"],
            )
        return {"ok": True, "prescription_id": prescription_id, "don_vi": moi}

    async def _dien_so_luong(
        self,
        conn: asyncpg.Connection,
        identity: StaffIdentity,
        prescription_id: str,
        don: dict[str, Any],
        so: Decimal,
    ) -> None:
        """Quầy điền (hoặc sửa phần mình điền) số lượng của dòng bác sĩ kê.

        Đơn vị: giữ đơn vị bác sĩ đã gõ; trống thì lấy đơn vị MẸ (chưa khai mẹ thì
        đơn vị gốc) — kho cần đơn vị để chọn lô. Số mua về NULL (= mua đủ số vừa điền).
        """
        if so < Decimal(str(don["dispensed_qty"] or 0)):
            raise ValidationError("Số lượng không nhỏ hơn số kho đã giao.")
        don_vi = (don["unit"] or "").strip() or await don_vi_ke_mac_dinh(
            conn, identity.clinic_id, don["drug_catalog_id"]
        )
        chu = f"{_chuoi_so(so)} {don_vi}".strip()
        await conn.execute(
            "UPDATE prescription SET quantity = $3, quantity_num = $4,"
            " unit = $5, lieu_ngay = NULL, so_ngay = NULL,"  # xem `thuoc/lieu_quay`
            # Đang bỏ tick (số mua 0) thì giữ bỏ tick; còn lại mua đủ số mới.
            " purchased_qty = CASE WHEN purchased_qty = 0 THEN 0 ELSE NULL END,"
            " so_luong_dien_boi = $6::uuid, so_luong_dien_luc = now(),"
            # Số bác sĩ kê gốc: giữ từ lần quầy sửa ĐẦU (NULL nếu bác sĩ để trống).
            " so_luong_ke_goc = CASE WHEN so_luong_dien_boi IS NULL"
            "   THEN quantity ELSE so_luong_ke_goc END,"
            " updated_at = now()"
            " WHERE id = $1::uuid AND clinic_id = $2::uuid",
            prescription_id,
            identity.clinic_id,
            chu,
            so,
            don_vi or None,
            identity.staff_id,
        )

    @asynccontextmanager
    async def _giao_dich(
        self, conn: asyncpg.Connection | None
    ) -> AsyncIterator[asyncpg.Connection]:
        """Giao dịch của người gọi (nếu có — chạy lồng, cùng khoá đã giữ) hoặc mới."""
        if conn is not None:
            async with conn.transaction():
                yield conn
            return
        async with self._pool.acquire() as moi, moi.transaction():
            yield moi

    async def luu_dong_them(
        self,
        *,
        visit_id: str,
        dong: list[dict[str, Any]],
        identity: StaffIdentity,
        conn: asyncpg.Connection | None = None,
    ) -> dict[str, Any]:
        """Lưu các dòng "lấy thêm thuốc" của quầy: dòng mới thì thêm, dòng quầy đã
        có (kèm ``id``) thì sửa. Không xoá dòng nào — bỏ thì bỏ tick (``chon``).

        Mỗi dòng: ``drug_catalog_id`` (bắt buộc, đang có hàng), ``quantity``,
        ``dosage``, ``caution``. ``conn``: giao dịch của người gọi ("Bán theo đơn này").
        """
        if not isinstance(dong, list) or len(dong) > 50:
            raise ValidationError("Danh sách thuốc thêm không hợp lệ.")
        cid = identity.clinic_id
        them: list[str] = []
        sua: list[str] = []
        async with self._giao_dich(conn) as conn:
            if not head_money_grant(identity, "thuoc", visit_id):
                await doi_quyen(
                    conn, identity, QUYEN, cau="Bạn chưa được thu tiền thuốc."
                )
            luot = await conn.fetchrow(
                "SELECT clinic_patient_id::text AS pid, status FROM visit"
                " WHERE clinic_id = $1::uuid AND visit_id = $2::uuid FOR UPDATE",
                cid,
                visit_id,
            )
            if luot is None:
                raise NotFoundError("Không tìm thấy lượt khám.")
            if await PharmacyService._da_thu_tien_thuoc(conn, identity, visit_id):
                raise ConflictError(
                    "Tiền thuốc của lượt này đã thu — huỷ phiếu thu trước rồi mới "
                    "thêm / sửa thuốc."
                )
            for d in dong:
                if not isinstance(d, dict):
                    raise ValidationError("Dòng thuốc không hợp lệ.")
                catalog = _chu(d.get("drug_catalog_id"), 64)
                so_luong = _chu(d.get("quantity"), 64)
                cach_dung = _chu(d.get("dosage"))
                luu_y = _chu(d.get("caution"))
                if not catalog:
                    raise ValidationError(
                        "Chọn thuốc từ danh mục (có giá) — thuốc ngoài danh mục "
                        "không thu tiền được."
                    )
                ten = await conn.fetchval(
                    "SELECT coalesce(name_base, name_raw) FROM drug_catalog"
                    " WHERE id = $1::uuid AND clinic_id = $2::uuid",
                    catalog,
                    cid,
                )
                if ten is None:
                    raise ValidationError(
                        "Thuốc này không có trong danh mục của phòng khám."
                    )
                if (
                    not so_luong
                    or await conn.fetchval(
                        "SELECT public.so_luong_tu_van_ban($1)", so_luong
                    )
                    is None
                ):
                    raise ValidationError(f"“{ten}”: ghi số lượng (vd “10 viên”).")
                pid = _chu(d.get("id"), 64)
                await chan_ke_dong_quay(conn, cid, visit_id, pid=pid, thuoc=catalog,
                                        quantity=so_luong)  # fmt: skip
                if pid:
                    cu = await conn.fetchrow(
                        "SELECT nguon, drug_catalog_id::text AS c, quantity,"
                        " dosage_instructions, caution, dispensed_qty, closed_at"
                        "  FROM prescription"
                        " WHERE id = $1::uuid AND clinic_id = $2::uuid"
                        "   AND visit_id = $3::uuid AND removed_at IS NULL FOR UPDATE",
                        pid,
                        cid,
                        visit_id,
                    )
                    if cu is None or cu["nguon"] != QUAY:
                        raise ValidationError("Chỉ sửa được dòng quầy thêm.")
                    if (
                        cu["c"],
                        cu["quantity"],
                        cu["dosage_instructions"],
                        cu["caution"],
                    ) == (
                        catalog,
                        so_luong,
                        cach_dung,
                        luu_y,
                    ):
                        continue
                    if cu["closed_at"] is not None or (cu["dispensed_qty"] or 0) > 0:
                        raise ConflictError(
                            f"“{ten}”: kho đã giao / chốt — không sửa được."
                        )
                    await conn.execute(
                        """
                        UPDATE prescription
                           SET drug_catalog_id = $3::uuid, drug_name_raw = $4,
                               quantity = $5,
                               quantity_num = public.so_luong_tu_van_ban($5),
                               unit = public.don_vi_tu_van_ban($5),
                               dosage_instructions = $6, caution = $7,
                               purchased_qty = NULL,
                               drug_mapped_by = $8::uuid, drug_mapped_at = now(),
                               updated_at = now()
                         WHERE id = $1::uuid AND clinic_id = $2::uuid
                        """,
                        pid,
                        cid,
                        catalog,
                        ten,
                        so_luong,
                        cach_dung,
                        luu_y,
                        identity.staff_id,
                    )
                    sua.append(pid)
                    await self._ghi_su_kien(
                        conn,
                        identity,
                        visit_id=visit_id,
                        prescription_id=pid,
                        hanh_dong="SUA",
                        nguon=QUAY,
                        so_luong=so_luong,
                    )
                    continue
                moi = str(uuid.uuid4())
                await conn.execute(
                    """
                    INSERT INTO prescription (
                        id, source_ref, clinic_patient_id, visit_id, drug_name_raw,
                        quantity, dosage_instructions, caution, clinic_id,
                        quantity_num, unit, created_by, nguon,
                        drug_catalog_id, drug_mapped_by, drug_mapped_at
                    )
                    VALUES ($1::uuid, $2, $3::uuid, $4::uuid, $5, $6, $7, $8,
                            $9::uuid, public.so_luong_tu_van_ban($6),
                            public.don_vi_tu_van_ban($6), $10::uuid, 'QUAY',
                            $11::uuid, $10::uuid, now())
                    """,
                    moi,
                    f"quay-rx-{visit_id}-{uuid.uuid4().hex}",
                    luot["pid"],
                    visit_id,
                    ten,
                    so_luong,
                    cach_dung,
                    luu_y,
                    cid,
                    identity.staff_id,
                    catalog,
                )
                them.append(moi)
                await self._ghi_su_kien(
                    conn,
                    identity,
                    visit_id=visit_id,
                    prescription_id=moi,
                    hanh_dong="THEM",
                    nguon=QUAY,
                    so_luong=so_luong,
                )
        return {"ok": True, "them": them, "sua": sua}


__all__ = ["QuayThuocService"]
