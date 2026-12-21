"""Sổ nghĩa vụ (chặng 3) — những gì kịch bản KB không đo được.

    scripts/test-nhanh.sh src/tests/services/test_so_nghia_vu_db.py

Khung KB chạy bên nhận một lần lúc đọc cuối ngày, mà bên nhận tính số HIỆN TẠI —
nên sự kiện của bước cuối ngày "được" sự kiện bước trước tính hộ. Ở đây chạy bên
nhận sau TỪNG bước, như worker thật (vài giây sau lệnh): thiếu sự kiện là số sai.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import asyncpg
import pytest

from clinicai.events.catalogue import SO_NGHIA_VU
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.tai_chinh.doc.nghia_vu import SoDu, so_du
from clinicai.services.tai_chinh.so_nghia_vu import ghi_chenh_nghia_vu
from tests.chay_nguoi_dua_tin import chay_ben_nhan
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_mo_phong_dong_tien_db import _lam_xong, _thu
from tests.services.test_tai_chinh_kb_dich_vu_db import (
    _bo,
    _ca,
    _chi_dinh,
    _luot,
    _xac_minh,
)
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca, _check_in
from tests.services.test_thu_truoc_lam_truoc_tick_db import day_thu_truoc
from tests.services.test_tra_bang_vi_db import _tra_vi

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000


async def _so(pool: asyncpg.Pool, khach: str) -> SoDu:  # noqa: F811
    await chay_ben_nhan(pool, SO_NGHIA_VU)
    luc = await pool.fetchval("SELECT clock_timestamp()")
    assert isinstance(luc, datetime)
    async with pool.acquire() as conn:
        return await so_du(conn, clinic_id=CLINIC, clinic_patient_id=khach, luc=luc)


async def _dung_vi_400(pool: asyncpg.Pool) -> tuple[str, str, Ca]:  # noqa: F811
    """Thu CK 400k, xác minh, khách bỏ dịch vụ → 400k vào ví. Trả (lượt, khách, ca)."""
    ca, ma = await _ca(pool, sa=400)
    v, o, so = await _luot(pool, ca, ma, "nghia_vu")
    await _xac_minh(pool, ca, v, await _thu(pool, ca, v, method="TRANSFER"))
    await _bo(pool, ca, o["sa"])
    assert await _so(pool, so.pid) == SoDu(400 * K, 0, 0, 0)
    return v, so.pid, ca


async def test_phieu_hoan_cho_roi_dong_doi_so_ngay_luc_bam(pool: asyncpg.Pool) -> None:  # noqa: F811
    v, khach, ca = await _dung_vi_400(pool)
    svc = HoanTienService(pool)
    kq = await svc.hoan_tien_thua(identity=ca.thu_ngan, visit_id=v)
    assert await _so(pool, khach) == SoDu(0, 0, 400 * K, 0), "lập chờ: ví → chờ hoàn"
    (rid,) = kq["refund_ids"]
    await svc.dong(
        identity=ca.thu_ngan,
        refund_id=rid,
        trang_thai="CANCELLED",
        reason="Khách đổi ý, để lại ví",
    )
    assert await _so(pool, khach) == SoDu(400 * K, 0, 0, 0), "đóng: chờ hoàn → ví"
    loai = await pool.fetch(
        "SELECT loai, su_kien_ten FROM so_nghia_vu"
        " WHERE clinic_patient_id = $1::uuid ORDER BY seq",
        khach,
    )
    assert [r["su_kien_ten"] for r in loai][-2:] == [
        "payment.refund_requested",
        "payment.refund_closed",
    ]
    assert {r["loai"] for r in loai[-2:]} == {"HOAN"}


async def test_mot_su_kien_ghi_mot_lan_va_so_chi_them(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, ma = await _ca(pool, sa=400, sb=100)
    v, o, so = await _luot(pool, ca, {"sa": ma["sa"]}, "nghia_vu")
    await _xac_minh(pool, ca, v, await _thu(pool, ca, v, method="TRANSFER"))
    await _bo(pool, ca, o["sa"])
    khach, luot = so.pid, f"luot:{v}"
    assert await _so(pool, khach) == SoDu(400 * K, 0, 0, 0)
    # Chênh THẬT chưa ai ghi: lượt mới 100k trả bằng ví, làm xong → chỉ phần "vi"
    # đổi (−100k); bên nhận chưa chạy nên sổ chưa có.
    # Làm trước thu sau: phòng xếp lúc chọn, khỏi chạy bên nhận xếp phòng (nó ghi
    # luôn sổ nghĩa vụ — mất chênh cần đo).
    async with day_thu_truoc(pool, False):
        v2 = await _check_in(pool, ca, khach, ca.loai_kham)
        o2 = (await _chi_dinh(pool, ca, v2, [ma["sb"]]))[ma["sb"]]
        await _tra_vi(pool, ca, v2)
        await _lam_xong(pool, ca, o2)
    sk = str(uuid.uuid4())
    async with pool.acquire() as conn:
        kw = {
            "clinic_id": CLINIC,
            "khach_ids": [khach],
            "luc": await conn.fetchval("SELECT now()"),
            "su_kien_id": sk,
        }
        assert await ghi_chenh_nghia_vu(conn, **kw) == 1
        assert await ghi_chenh_nghia_vu(conn, **kw) == 0, "tới lần hai: không ghi"
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute(
                "UPDATE so_nghia_vu SET so_du_vi = 0 WHERE phan = $1", luot
            )
        with pytest.raises(asyncpg.CheckViolationError):
            await conn.execute(
                "INSERT INTO so_nghia_vu (clinic_id, clinic_patient_id, phan,"
                " visit_id, loai, chenh_vi, chenh_nhan_truoc, chenh_cho_hoan,"
                " chenh_khach_no, so_du_vi, so_du_nhan_truoc, so_du_cho_hoan,"
                " so_du_khach_no, luc) VALUES ($1::uuid, $2::uuid, $3, $4::uuid,"
                " 'DOI_CHIEU', 1, 0, 0, 0, 1, 0, 0, 0, now())",
                CLINIC,
                khach,
                luot,
                v,
            )
    assert await _so(pool, khach) == SoDu(300 * K, 0, 0, 0)
