"""Khách còn nợ đọc SỔ NGHĨA VỤ (tài chính chặng 4) — DB thật.

    scripts/test-nhanh.sh src/tests/services/test_khach_no_doc_so_nghia_vu_db.py

Tuyền chốt 22/12: (1) chỉ lượt ĐÃ VỀ là nợ — khách đang ở quầy chưa trả chưa là
nợ; (2) chuyển khoản CHỜ xác minh là ĐÃ TRẢ — đã có dòng "CK chưa về" riêng ở việc
tồn, tính thêm vào nợ là đếm một số tiền hai lần.
"""

from __future__ import annotations

import asyncpg
import pytest

from clinicai.events.catalogue import CONG_NO, SO_NGHIA_VU, SO_NO
from clinicai.services.cong_no_service import CongNoService, doc_khach_con_no
from clinicai.services.tai_chinh.doc.nghia_vu import no_luot_tai
from tests.chay_nguoi_dua_tin import chay_ben_nhan
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_mo_phong_dong_tien_db import (  # noqa: F401
    _lam_truoc_thu_sau,  # dây "thu trước khi làm" tắt — làm xong khi chưa trả
    _lam_xong,
    _luot,
    _thu,
    _ve,
)
from tests.services.test_thu_tien_xep_phong_mang_sang_db import _dung

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _no(pool: asyncpg.Pool) -> dict[str, int]:  # noqa: F811
    """{lượt: số tiền} của "Khách còn nợ" (không chọn cơ sở)."""
    await chay_ben_nhan(pool, CONG_NO, SO_NO, SO_NGHIA_VU)
    async with pool.acquire() as conn:
        kq = await doc_khach_con_no(conn, CLINIC)
    return {d["visit_id"]: d["so_tien"] for d in kq["ds"]}


async def test_chi_luot_da_ve_moi_la_no(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca = await _dung(pool)
    v, o = await _luot(pool, ca)
    await _lam_xong(pool, ca, o)
    # Làm xong, chưa trả, khách còn ở phòng khám → chưa là nợ.
    assert v not in await _no(pool)
    await CongNoService(pool).ghi(identity=ca.le_tan, visit_id=v, ly_do="Quên ví")
    await _ve(pool, ca, v)
    # Về rồi → nợ đúng giá siêu âm (300.000đ, ``_luot``) + phí khám nếu có.
    no = await _no(pool)
    assert v in no and no[v] >= 300_000


async def test_ck_cho_xac_minh_khong_tinh_la_no(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca = await _dung(pool)
    v, o = await _luot(pool, ca)
    await _thu(pool, ca, v, method="TRANSFER")  # CK → chờ xác minh
    await _lam_xong(pool, ca, o)
    await _ve(pool, ca, v)
    assert v not in await _no(pool)


async def test_h6_khach_no_tai_moc_xem_ngay_cu_ra_dung_so(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    """H6 "Khách còn nợ cuối ngày": đọc TẠI mốc — trước lúc khách về thì lượt chưa
    là nợ, sau lúc về thì là nợ; xem lại mốc cũ không đổi số."""
    ca = await _dung(pool)
    v, o = await _luot(pool, ca)
    await _lam_xong(pool, ca, o)
    await CongNoService(pool).ghi(identity=ca.le_tan, visit_id=v, ly_do="Quên ví")
    await chay_ben_nhan(pool, CONG_NO, SO_NO, SO_NGHIA_VU)
    truoc_ve = await pool.fetchval("SELECT clock_timestamp()")
    await _ve(pool, ca, v)
    await chay_ben_nhan(pool, CONG_NO, SO_NO, SO_NGHIA_VU)
    sau_ve = await pool.fetchval("SELECT clock_timestamp()")
    async with pool.acquire() as conn:
        assert v not in await no_luot_tai(conn, CLINIC, truoc_ve)
        assert (await no_luot_tai(conn, CLINIC, sau_ve)).get(v, 0) >= 300_000
        # Mốc cũ đọc lại sau khi đã có thêm dòng sổ: vẫn như cũ.
        assert v not in await no_luot_tai(conn, CLINIC, truoc_ve)
