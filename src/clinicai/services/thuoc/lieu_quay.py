"""Quầy thu thuốc sửa LIỀU × SỐ NGÀY của dòng bác sĩ kê (Tuyền 03/12/2026).

"Bê nguyên màn đó cho thu ngân": bàn khám kê theo liều 1 ngày × số ngày, số lượng do
máy tính (`cach_dung_db.chuan_hoa_dong`). Quầy sửa đi CÙNG phép tính ấy nên bác sĩ lưu
lại đơn ra đúng số quầy đã sửa — hết cảnh số quầy bị đè. Số lượng ghi qua cổng quầy
(`QuayThuocService._dien_so_luong`: người + lúc + số bác sĩ kê gốc). Chỉ khi chưa thu
(`_khoa_dong`). Cách dùng / lưu ý vẫn của bác sĩ — quầy chỉ xem.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from clinicai.api.exceptions import ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.services.pharmacy_service import PharmacyService
from clinicai.services.quay_thuoc_service import BAC_SI, QuayThuocService
from clinicai.services.thuoc.cach_dung import so_luong_theo_lieu
from clinicai.services.thuoc.cach_dung_db import (
    cach_tinh_dong,
    chuan_hoa_dong,
    doc_don_vi_lieu,
)


async def gan_don_vi_lieu(
    pool: Any, clinic_id: str, don: dict[str, Any]
) -> dict[str, Any]:
    """Đơn bán của quầy (`QuayThuocService.doc`) + đơn vị liều mỗi dòng bác sĩ kê, để ô
    ghi đúng như bàn khám "Liều dùng (viên/ngày)" — cùng `doc_don_vi_lieu` — và câu
    "2 viên × 30 ngày = 60 viên → 1 hộp (1 hộp = 60 viên)" như bàn khám (03/12)."""
    ids = [d["drug_catalog_id"] for d in don["dong"] if d["drug_catalog_id"]]
    async with pool.acquire() as conn:
        dvl = await doc_don_vi_lieu(conn, clinic_id, ids) if ids else {}
    for d in don["dong"]:
        x = dvl.get(d["drug_catalog_id"] or "")
        d["don_vi_lieu"] = x.lieu if x else None
        d["so_luong_cach_tinh"] = cach_tinh_dong(d, x)
    return don


async def sua_lieu_ngay(
    svc: QuayThuocService,
    *,
    prescription_id: str,
    lieu_ngay: Any,
    so_ngay: Any,
    identity: StaffIdentity,
) -> dict[str, Any]:
    """Ghi liều + số ngày; đủ cả hai (thuốc kho) thì số lượng = liều × ngày.

    Ô rác → 422 câu tiếng Việt, không ghi gì. Không đổi gì → không ghi vết giả."""
    async with svc._pool.acquire() as conn, conn.transaction():
        don = await svc._khoa_dong(conn, identity, prescription_id)
        if don["nguon"] != BAC_SI:
            raise ValidationError("Liều × số ngày chỉ có ở thuốc bác sĩ kê.")
        thuoc = str(don["drug_catalog_id"] or "")
        dvl = (await doc_don_vi_lieu(conn, identity.clinic_id, [thuoc])).get(thuoc)
        ra = chuan_hoa_dong(
            {"drug_name": don["drug_name_raw"], "lieu_ngay": lieu_ngay,
             "so_ngay": so_ngay, "quantity": don["quantity"]},
            dvl,
        )  # fmt: skip
        cu = await conn.fetchrow(
            "SELECT lieu_ngay, so_ngay FROM prescription"
            " WHERE id = $1::uuid AND clinic_id = $2::uuid AND removed_at IS NULL",
            prescription_id,
            identity.clinic_id,
        )
        lieu, ngay = ra["lieu_ngay"], ra["so_ngay"]
        so = (
            Decimal(so_luong_theo_lieu(lieu, ngay, dvl.lieu_moi_ban))
            if lieu is not None and ngay is not None and dvl is not None
            else None
        )
        so_cu = don["quantity_num"]
        doi_so = so is not None and (so_cu is None or Decimal(str(so_cu)) != so)
        if not doi_so and (cu["lieu_ngay"], cu["so_ngay"]) == (lieu, ngay):
            return {"ok": True, "prescription_id": prescription_id}
        if so is not None and dvl is not None and doi_so:  # mypy: so/dvl không None
            if so < await PharmacyService._da_phan_lo(conn, identity, prescription_id):
                raise ValidationError("Kho đã chọn lô nhiều hơn — nhờ kho bỏ bớt lô.")
            # Số tính theo đơn vị bán của liều (`dvl.ban`), không theo chữ bác sĩ gõ.
            dong = {**don, "unit": dvl.ban}
            await svc._dien_so_luong(conn, identity, prescription_id, dong, so)
        # Sau `_dien_so_luong` (nó xoá liều khi quầy gõ thẳng số lượng): ghi liều mới.
        await conn.execute(
            "UPDATE prescription SET lieu_ngay = $3, so_ngay = $4, updated_at = now()"
            " WHERE id = $1::uuid AND clinic_id = $2::uuid",
            prescription_id,
            identity.clinic_id,
            lieu,
            ngay,
        )
        await svc._ghi_su_kien(
            conn,
            identity,
            visit_id=str(don["visit_id"]),
            prescription_id=prescription_id,
            hanh_dong="SUA_LIEU_NGAY",
            nguon=BAC_SI,
            so_luong=ra["quantity"] if doi_so else None,
            so_luong_cu=don["quantity"],
            ten_thuoc=don["drug_name_raw"],
        )
    return {"ok": True, "prescription_id": prescription_id, "so_luong": ra["quantity"]}
