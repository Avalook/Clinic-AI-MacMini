"""Quản lý xử lý nợ (tài chính chặng 3b, M14): xoá nợ, khôi phục, số ngày nhắc.

    scripts/test-nhanh.sh src/tests/services/test_xu_ly_no_db.py

KB10 chạy qua ba lớp (dòng tiền, doanh thu, nghĩa vụ) bằng khung KB: xoá nợ không
đổi tiền, không đổi doanh thu; nợ giảm, "nợ đã xoá" tăng — phương trình cân có số
hạng ấy (`tests/tai_chinh_kb.kiem_ky_vong_can`).
"""

from __future__ import annotations

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError, ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.core.exceptions import SafetyGateError
from clinicai.events.catalogue import SO_NGHIA_VU
from clinicai.services.bill_service import hoa_don_con_no
from clinicai.services.cong_no_service import CongNoService
from clinicai.services.tai_chinh.doc.no_va_vi import no_va_vi
from clinicai.services.tai_chinh.ghi.xu_ly_no import (
    dat_so_ngay_nhac,
    khoi_phuc_no,
    xoa_no,
)
from tests.chay_nguoi_dua_tin import chay_ben_nhan
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_luot_kham_service_db import _nguoi
from tests.services.test_mo_phong_dong_tien_db import _lam_xong, _thu, _ve
from tests.services.test_tai_chinh_kb_dich_vu_db import (  # noqa: F401
    _ca,
    _lam_truoc_thu_sau,
    _luot,
)
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca
from tests.tai_chinh_kb import THEO_LOP, Ngay, SoKB

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000


async def _quan_ly(pool: asyncpg.Pool, ca: Ca) -> StaffIdentity:  # noqa: F811
    async with pool.acquire() as conn:
        return await _nguoi(conn, ca.loc, "MANAGEMENT")


async def _no_500(
    pool: asyncpg.Pool,  # noqa: F811
    lop: str = "nghia_vu",
) -> tuple[Ca, str, SoKB]:
    """Làm xong dịch vụ 500k, chưa trả → khách nợ 500k. Trả (ca, lượt, sổ KB)."""
    ca, ma = await _ca(pool, sa=500)
    v, o, so = await _luot(pool, ca, ma, lop)
    await _lam_xong(pool, ca, o["sa"])
    return ca, v, so


@THEO_LOP
async def test_kb10_xoa_no_khoi_phuc_roi_khach_tra(
    pool: asyncpg.Pool,  # noqa: F811
    lop: str,
) -> None:
    """Ngày 1 làm 500k chưa trả, quản lý xoá nợ. Ngày 2 khôi phục. Ngày 3 khách
    trả đủ."""
    ca, v, so = await _no_500(pool, lop)
    ql = await _quan_ly(pool, ca)
    x = await xoa_no(pool, ql, visit_id=v, ly_do="Khách hoàn cảnh khó khăn")
    assert x["so_tien"] == 500 * K
    await so.het_ngay(Ngay(dt=500, xoa=500))
    await khoi_phuc_no(pool, ql, xoa_no_id=x["xoa_no_id"], ly_do="Khách hẹn trả")
    await so.het_ngay(Ngay(no=500))
    await _thu(pool, ca, v)
    await so.het_ngay(Ngay(tien=500))
    await so.ket_thuc()


async def _con_phai_thu(pool: asyncpg.Pool, v: str) -> tuple[int, list[str]]:  # noqa: F811
    async with pool.acquire() as conn:
        hd = await hoa_don_con_no(conn, clinic_id=CLINIC, visit_id=v)
    return sum(int(d.thanh_tien or 0) for d in hd.dong), hd.canh_bao


async def test_quay_khong_doi_lai_no_da_xoa_khoi_phuc_thi_thu_duoc(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    """Xoá rồi thì quầy / check-out / công nợ (cùng đọc hoá đơn còn nợ) không đòi
    nữa; khách muốn trả thì khôi phục trước."""
    ca, v, so = await _no_500(pool)
    ql = await _quan_ly(pool, ca)
    truoc, _ = await _con_phai_thu(pool, v)
    x = await xoa_no(pool, ql, visit_id=v, ly_do="Khách hoàn cảnh khó khăn")
    sau, canh_bao = await _con_phai_thu(pool, v)
    assert truoc - sau == 500 * K
    assert any("đã xoá nợ 500.000đ" in c for c in canh_bao)
    await so.het_ngay(Ngay(dt=500, xoa=500))
    await khoi_phuc_no(pool, ql, xoa_no_id=x["xoa_no_id"], ly_do="Khách muốn trả")
    assert (await _con_phai_thu(pool, v))[0] == truoc
    await _thu(pool, ca, v)
    await so.het_ngay(Ngay(tien=500))
    await so.ket_thuc()


async def test_chan_dung_cho(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, v, _ = await _no_500(pool)
    ql = await _quan_ly(pool, ca)
    with pytest.raises(SafetyGateError):
        await xoa_no(pool, ca.thu_ngan, visit_id=v, ly_do="Thu ngân tự xoá")
    with pytest.raises(ValidationError):
        await xoa_no(pool, ql, visit_id=v, ly_do="  ab ")
    with pytest.raises(ValidationError):
        await xoa_no(pool, ql, visit_id="rac", ly_do="Lý do đủ dài")
    x = await xoa_no(pool, ql, visit_id=v, ly_do="Khách hoàn cảnh khó khăn")
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    with pytest.raises(ConflictError, match="không còn nợ"):
        await xoa_no(pool, ql, visit_id=v, ly_do="Bấm lần hai")
    await khoi_phuc_no(pool, ql, xoa_no_id=x["xoa_no_id"], ly_do="Khách hẹn trả")
    with pytest.raises(ConflictError, match="đã được khôi phục"):
        await khoi_phuc_no(pool, ql, xoa_no_id=x["xoa_no_id"], ly_do="Lần hai nữa")
    # Khôi phục xong thì xoá lại được (một lần còn hiệu lực mỗi lượt).
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    await xoa_no(pool, ql, visit_id=v, ly_do="Xoá lại sau khi khôi phục")
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await pool.execute(
            "UPDATE xoa_no SET so_tien = 1 WHERE id = $1::uuid", x["xoa_no_id"]
        )
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await pool.execute("DELETE FROM xoa_no WHERE id = $1::uuid", x["xoa_no_id"])


async def test_hai_nguoi_cung_xoa_mot_luot_mot_nguoi_thang(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    """Bất biến "một lượt một lần xoá còn hiệu lực" ép ở DB (chỉ mục duy nhất
    một phần) — giao dịch 1 chưa commit, giao dịch 2 chèn trùng phải đợi rồi thua."""
    ca, v, _ = await _no_500(pool)
    ql = await _quan_ly(pool, ca)
    khach = await pool.fetchval(
        "SELECT clinic_patient_id::text FROM visit WHERE visit_id = $1::uuid", v
    )
    sql = (
        "INSERT INTO xoa_no (clinic_id, clinic_patient_id, visit_id, so_tien,"
        " ly_do, boi) VALUES ($1::uuid, $2::uuid, $3::uuid, 500000,"
        " 'Người thứ nhất', $4::uuid)"
    )
    async with pool.acquire() as c1:
        tx = c1.transaction()
        await tx.start()
        await c1.execute(sql, CLINIC, khach, v, ql.staff_id)
        async with pool.acquire() as c2:
            await c2.execute("SET lock_timeout = '300ms'")
            with pytest.raises(asyncpg.LockNotAvailableError):
                await c2.execute(sql, CLINIC, khach, v, ql.staff_id)
        await tx.commit()
    with pytest.raises(ConflictError):
        await xoa_no(pool, ql, visit_id=v, ly_do="Người thứ hai bấm sau")


async def test_man_no_va_vi_va_so_ngay_nhac(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, v, _ = await _no_500(pool)
    ql = await _quan_ly(pool, ca)
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    # Khách còn trong phòng khám: chưa là NỢ (cùng luật "Khách còn nợ", 22/12).
    man = await no_va_vi(pool, ql)
    assert not [d for d in man["no"] if d["visit_id"] == v]
    await CongNoService(pool).ghi(identity=ca.le_tan, visit_id=v, ly_do="Quên ví")
    await _ve(pool, ca, v)
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    man = await no_va_vi(pool, ql)
    (dong,) = [d for d in man["no"] if d["visit_id"] == v]
    assert dong["so_tien"] == 500 * K
    assert dong["nhom_tuoi"] == "0–7 ngày" and not dong["can_nhac"]
    assert dong["co_the_xoa"] and man["co_the_xu_ly"]
    with pytest.raises(SafetyGateError):
        await no_va_vi(pool, ca.le_tan)

    x = await xoa_no(pool, ql, visit_id=v, ly_do="Khách hoàn cảnh khó khăn")
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    man = await no_va_vi(pool, ql)
    assert not [d for d in man["no"] if d["visit_id"] == v], "đã xoá: hết nợ"
    (da,) = [d for d in man["da_xoa"] if d["id"] == x["xoa_no_id"]]
    assert da["con_hieu_luc"] and da["co_the_khoi_phuc"] and da["boi"]

    cu = man["so_ngay_nhac"]
    r = await dat_so_ngay_nhac(pool, ql, so_ngay="15")
    assert r == {"so_ngay": 15, "so_ngay_cu": cu}
    assert (await no_va_vi(pool, ql))["so_ngay_nhac"] == 15
    for rac in (0, 366, "abc", None, True, 1.5):
        with pytest.raises(ValidationError):
            await dat_so_ngay_nhac(pool, ql, so_ngay=rac)
    with pytest.raises(SafetyGateError):
        await dat_so_ngay_nhac(pool, ca.thu_ngan, so_ngay=7)
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await pool.execute("UPDATE nhac_no_cai_dat SET so_ngay = 1")
