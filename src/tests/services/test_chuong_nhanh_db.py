"""Chuông dừng sớm ở 50 dòng phải ra ĐÚNG như câu cũ đọc hết rồi xếp (25/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_chuong_nhanh_db.py

Câu cũ giữ lại ở đây làm CHUẨN đối chiếu, chạy trên dữ liệu ngẫu nhiên có đủ thứ dễ
sai: một sự việc báo nhiều vai, đích danh trùng với vai, người đã ẩn, "chỉ định bị bỏ"
hết hạn, hàng ghi cả vai lẫn tên, nhiều hơn 50 dòng.
"""

from __future__ import annotations

import dataclasses
import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg
import pytest

from clinicai.api.identity import ClinicRole, StaffIdentity
from clinicai.services.chuong_sql import CHUONG_50_DAU_SQL
from clinicai.services.thong_bao_service import ThongBaoService
from tests.services.test_luot_kham_service_db import CLINIC, _nguoi

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

_CHUAN_SQL = """
WITH cua_toi AS (
SELECT t.id, t.muc_do, t.tao_luc,
       row_number() OVER (
           PARTITION BY CASE WHEN t.nguon_id IS NOT NULL
                THEN md5(concat_ws('|', t.nguon, t.nguon_id,
                                   t.tieu_de, coalesce(t.noi_dung, '')))
                ELSE t.id::text END
           ORDER BY t.tao_luc, t.id) AS rn
  FROM public.thong_bao t
 WHERE t.clinic_id = $1::uuid
   AND t.da_xu_ly_luc IS NULL
   AND (t.vai_nhan = ANY($2::text[]) OR t.nguoi_nhan_staff_id = $3::uuid)
   AND NOT EXISTS (
       SELECT 1 FROM public.thong_bao_an_cua_toi a
        WHERE a.clinic_id = t.clinic_id AND a.staff_id = $3::uuid
          AND a.thong_bao_id = t.id)
   AND NOT (t.nguon = 'bo_chi_dinh'
            AND t.tao_luc < (date_trunc(
                    'day', now() AT TIME ZONE 'Asia/Ho_Chi_Minh')
                AT TIME ZONE 'Asia/Ho_Chi_Minh'))
)
SELECT id::text, muc_do, tao_luc FROM cua_toi WHERE rn = 1
 ORDER BY (muc_do = 'KHAN') DESC, tao_luc DESC LIMIT 50
"""

_VAI = ["CSKH", "MANAGEMENT", "RECEPTION", "PHARMACIST"]


async def _hai_nguoi(pool: asyncpg.Pool) -> tuple[StaffIdentity, StaffIdentity]:
    async with pool.acquire() as conn:
        loc = await conn.fetchval(
            "SELECT id::text FROM clinic_location WHERE clinic_id = $1::uuid LIMIT 1",
            CLINIC,
        )
        return await _nguoi(conn, loc, "CSKH"), await _nguoi(conn, loc, "MANAGEMENT")


async def _rac_ngau_nhien(
    conn: asyncpg.Connection, rd: random.Random, toi: str, khac: str, so: int
) -> None:
    """`so` thông báo ngẫu nhiên; mã nguồn lấy từ tập nhỏ để hay trùng sự việc."""
    goc = datetime.now(UTC)
    dai = uuid.uuid4().hex[:6]
    for i in range(so):
        nguoi = rd.choice([None, None, toi, khac])
        vai = rd.choice([*_VAI, None]) if nguoi else rd.choice(_VAI)
        tb = await conn.fetchval(
            """
            INSERT INTO thong_bao (clinic_id, vai_nhan, nguoi_nhan_staff_id, muc_do,
                                   tieu_de, noi_dung, nguon, nguon_id,
                                   nguoi_goi_staff_id, tao_luc)
            VALUES ($1::uuid, $2, $3::uuid, $4, $5, $6, $7, $8, $9::uuid, $10)
            ON CONFLICT DO NOTHING RETURNING id
            """,
            CLINIC,
            vai,
            nguoi,
            rd.choice(["KHAN", "THUONG", "THUONG"]),
            "Kết quả về",
            rd.choice(["Nội dung A", "Nội dung B"]),
            rd.choice(["ket_qua_ve", "ket_qua_ve", "bo_chi_dinh"]),
            rd.choice([None, *(f"{dai}-{n}" for n in range(so // 3))]),
            khac,
            # Lệch micro giây để không có hai hàng cùng giờ (thứ tự luôn xác định).
            goc - timedelta(hours=rd.randrange(0, 72), microseconds=i),
        )
        if tb and rd.random() < 0.15:
            await conn.execute(
                "INSERT INTO thong_bao_an_cua_toi (clinic_id, staff_id, thong_bao_id)"
                " VALUES ($1::uuid, $2::uuid, $3)",
                CLINIC,
                rd.choice([toi, khac]),
                tb,
            )


def _theo_gio(rows: list[Any]) -> list[tuple[tuple[bool, datetime], set[str]]]:
    """Gom hàng CÙNG mức độ + CÙNG giờ, giữ thứ tự nhóm.

    Thông báo tạo trong một giao dịch trùng giờ tới micro giây (DB test có rác của
    test khác, prod cũng có); câu cũ không định thứ tự giữa chúng nên không so.
    """
    khoa = [(r["muc_do"] == "KHAN", r["tao_luc"]) for r in rows]
    nhom: dict[tuple[bool, datetime], set[str]] = {k: set() for k in khoa}
    for k, r in zip(khoa, rows, strict=True):
        nhom[k].add(str(r["id"]))
    return list(nhom.items())


@pytest.mark.parametrize("hat", range(6))
async def test_ra_dung_nhu_cau_cu(pool: asyncpg.Pool, hat: int) -> None:
    rd = random.Random(hat)
    toi, khac = await _hai_nguoi(pool)
    dem = 0
    async with pool.acquire() as conn:
        await _rac_ngau_nhien(
            conn, rd, str(toi.staff_id), str(khac.staff_id), rd.choice([40, 150, 300])
        )
        for vai in ([], ["CSKH"], ["CSKH", "MANAGEMENT"], sorted(_VAI)):
            for ai in (toi, khac):
                tham = (CLINIC, vai, str(ai.staff_id))
                cu = _theo_gio(await conn.fetch(_CHUAN_SQL, *tham))
                moi = _theo_gio(await conn.fetch(CHUONG_50_DAU_SQL, *tham))
                assert [k for k, _ in moi] == [k for k, _ in cu], (hat, vai)
                # Nhóm cuối có thể bị cắt ở dòng 50 giữa các hàng cùng giờ.
                assert moi[:-1] == cu[:-1], (hat, vai)
                assert [len(n) for _, n in moi] == [len(n) for _, n in cu]
                dem += len(cu)
    assert dem > 100, "dữ liệu thử quá ít, không đo được gì"


async def test_cua_toi_tra_dung_thu_tu_do_len_dau(pool: asyncpg.Pool) -> None:
    """Qua đúng cửa màn hình gọi, người nhiều vai."""
    toi, khac = await _hai_nguoi(pool)
    toi = dataclasses.replace(toi, vai_theo_vi_tri=frozenset({ClinicRole.RECEPTION}))
    async with pool.acquire() as conn:
        await _rac_ngau_nhien(
            conn, random.Random(99), str(toi.staff_id), str(khac.staff_id), 120
        )
        cu = _theo_gio(
            await conn.fetch(_CHUAN_SQL, CLINIC, toi.ds_vai(), str(toi.staff_id))
        )
    ra = await ThongBaoService(pool).cua_toi(identity=toi)
    moi = _theo_gio(ra)
    assert [k for k, _ in moi] == [k for k, _ in cu]
    assert moi[:-1] == cu[:-1]
    do = [t["muc_do"] == "KHAN" for t in ra]
    assert do == sorted(do, reverse=True)
