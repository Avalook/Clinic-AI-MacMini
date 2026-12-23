"""Gói trả trước không giảm giá và không trả thiếu được (soát lượt hai, 23/12/2026).

Khi dừng gói, quầy hoàn theo SỐ BUỔI còn lại × đơn giá, sổ doanh thu cũng theo đơn giá.
Hai cách chỉ bằng nhau khi khách đã nộp đủ đơn giá từng buổi: mở giảm giá / trả thiếu
cho gói thì phải sửa cách hoàn trước, không thì hoàn thừa tiền.

scripts/test-nhanh.sh src/tests/services/test_tai_chinh_goi_giam_gia_db.py
"""

from __future__ import annotations

from typing import Any

import asyncpg
import pytest

from clinicai.api.exceptions import ValidationError
from tests.services.test_lieu_trinh_db import dang_ky, dung_ca, luot, tao
from tests.services.test_lieu_trinh_tien_db import tra_truoc
from tests.services.test_tai_chinh_sua_loi_2312_goi_thuoc_db import GIAM_20, _thu_lt

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest.mark.parametrize("them", [GIAM_20, {"thuc_thu": 4000}])
async def test_goi_tra_truoc_phai_nop_du_don_gia(
    pool: asyncpg.Pool, them: dict[str, Any]
) -> None:
    ca = await dung_ca(pool)
    lt = await tao(ca, await luot(ca, dieu_tri=True, ngay_truoc=3), 5)
    await dang_ky(ca, lt["id"])
    v = await luot(ca, dieu_tri=True)
    await tra_truoc(ca, v, lt["id"], 5)
    with pytest.raises(ValidationError, match="trả trước"):
        await _thu_lt(ca, v, **them)
