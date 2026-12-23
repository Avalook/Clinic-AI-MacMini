"""Số dư đầu kỳ của sổ doanh thu + sổ nghĩa vụ (M4).

scripts/test-nhanh.sh src/tests/services/test_tai_chinh_dau_ky_db.py
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import asyncpg
import pytest

from clinicai.core.clock import CLINIC_TZ, hom_nay_vn
from clinicai.events.catalogue import SO_DOANH_THU, SO_NGHIA_VU
from clinicai.services.tai_chinh import dau_ky
from clinicai.services.tai_chinh.doc.nghia_vu import (
    khach_no_ky,
    no_luot_da_ve,
    no_luot_tai,
)
from clinicai.services.tai_chinh.doc.tong_hop import (
    lech_cac_khach,
    lech_tu_moc,
    tong_hop_ky,
)
from clinicai.services.tai_chinh.so_nghia_vu import ghi_chenh_nghia_vu
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_mo_phong_dong_tien_db import _lam_xong, _thu
from tests.services.test_tai_chinh_kb_dich_vu_db import (  # noqa: F401
    _ca,
    _lam_truoc_thu_sau,
    _luot,
)

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _bat_so_bay_gio(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Phòng khám test như lúc vừa áp migration: chưa nạp đầu kỳ."""
    await pool.execute(
        "INSERT INTO tai_chinh_moc (clinic_id) VALUES ($1::uuid)"
        " ON CONFLICT (clinic_id) DO UPDATE SET nap_xong = false,"
        " nap_bat_dau = NULL, nap_den = NULL, nap_den_id = NULL",
        CLINIC,
    )


async def test_no_cu_khong_ai_cham_van_co_trong_so(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    ca, ma = await _ca(pool, sa=500)
    v, o, _ = await _luot(pool, ca, ma, "nghia_vu")
    await _lam_xong(pool, ca, o["sa"])
    # Lượt mở từ hôm trước = khách đã về, còn nợ.
    await pool.execute(
        "UPDATE visit SET created_at = created_at - interval '1 day'"
        " WHERE visit_id = $1::uuid",
        v,
    )
    # Sự kiện của ca này coi như xảy ra TRƯỚC khi có sổ: không bên nhận sổ nào đọc.
    await pool.execute(
        "UPDATE event_delivery SET status = 'DONE', processed_at = now()"
        " WHERE consumer = ANY($1::text[]) AND status <> 'DONE'",
        [SO_DOANH_THU, SO_NGHIA_VU],
    )
    await _bat_so_bay_gio(pool)
    async with pool.acquire() as conn:
        assert v not in {r["visit_id"] for r in await no_luot_da_ve(conn, CLINIC)}

    while await dau_ky.nap_mot_vong(pool):
        pass

    tu = dt.datetime.combine(hom_nay_vn(), dt.time(0), CLINIC_TZ)
    den = tu + dt.timedelta(days=1)
    async with pool.acquire() as conn:
        no = {r["visit_id"]: r for r in await no_luot_da_ve(conn, CLINIC)}
        assert no[v]["so_tien"] == 500_000
        assert no[v]["ly_do"] == "Nợ từ trước khi bật sổ"
        # Ngày bật sổ: đầu kỳ là số đầu, không làm phép cân lệch giả…
        pid = str(
            await conn.fetchval(
                "SELECT clinic_patient_id FROM visit WHERE visit_id = $1::uuid", v
            )
        )
        assert pid not in await lech_cac_khach(conn, CLINIC, tu=tu, den=den)
        # … và khách còn nợ đầu kỳ đã gồm khoản cũ.
        ky = await khach_no_ky(conn, CLINIC, tu_luc=tu, den_luc=den)
        # Chỉ xét khoản của ca này: phòng khám test còn nợ của bài khác.
        dau = await no_luot_tai(conn, CLINIC, tu, dau_ky_den=den)
        assert dau[v] == 500_000
        assert ky["dau"] == sum(dau.values())
        assert (await no_luot_tai(conn, CLINIC, den))[v] == 500_000


async def _no_cu_500(pool: asyncpg.Pool) -> str:  # noqa: F811
    """Lượt hôm trước còn nợ 500k, phòng khám vừa bật sổ, chưa nạp đầu kỳ."""
    ca, ma = await _ca(pool, sa=500)
    v, o, _ = await _luot(pool, ca, ma, "nghia_vu")
    await _lam_xong(pool, ca, o["sa"])
    await pool.execute(
        "UPDATE visit SET created_at = created_at - interval '1 day'"
        " WHERE visit_id = $1::uuid",
        v,
    )
    await pool.execute(
        "UPDATE event_delivery SET status = 'DONE', processed_at = now()"
        " WHERE consumer = ANY($1::text[]) AND status <> 'DONE'",
        [SO_DOANH_THU, SO_NGHIA_VU],
    )
    await _bat_so_bay_gio(pool)
    return v


def _hong_luot(monkeypatch: pytest.MonkeyPatch, v: str, so_lan: int) -> list[int]:
    """Lượt ``v`` nạp hỏng ``so_lan`` lần đầu; trả bộ đếm số lần đã thử."""
    that, lan = ghi_chenh_nghia_vu, [0]

    async def ghi(conn: asyncpg.Connection, **kw: Any) -> int:
        if list(kw["visit_ids"]) == [v]:
            lan[0] += 1
        if v in kw["visit_ids"] and lan[0] <= so_lan:
            raise RuntimeError("giả lập nạp hỏng")
        return await that(conn, **kw)

    monkeypatch.setattr(dau_ky, "ghi_chenh_nghia_vu", ghi)
    return lan


async def _no_va_can(pool: asyncpg.Pool, v: str) -> tuple[int, dict[str, Any]]:  # noqa: F811
    tu = dt.datetime.combine(hom_nay_vn(), dt.time(0), CLINIC_TZ)
    async with pool.acquire() as conn:
        no = {r["visit_id"]: r["so_tien"] for r in await no_luot_da_ve(conn, CLINIC)}
        kq = await tong_hop_ky(conn, CLINIC, tu=tu, den=tu + dt.timedelta(days=1))
    return int(no.get(v, 0)), dict(kq["can"])


async def test_luot_nap_hong_thoang_qua_duoc_nap_lai(
    pool: asyncpg.Pool,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    v = await _no_cu_500(pool)
    _hong_luot(monkeypatch, v, 2)
    while await dau_ky.nap_mot_vong(pool):
        pass
    no, can = await _no_va_can(pool, v)
    assert no == 500_000
    assert can["chua_vao_so"]["luot_dau_ky_hong"] == 0


async def test_luot_nap_hong_mai_thi_bao_cao_noi_ra(
    pool: asyncpg.Pool,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Hỏng mãi: không giữ hai sổ đứng chờ vô hạn, nhưng báo cáo phải nói thiếu và
    lần khởi động worker sau phải thử lại."""
    v = await _no_cu_500(pool)
    lan = _hong_luot(monkeypatch, v, 10_000)
    vong = 0
    while await dau_ky.nap_mot_vong(pool):
        vong += 1
        assert vong < 50, "nạp hỏng mãi thì phải thôi chờ"
    assert lan[0] >= 3, "phải thử lại vài lần trước khi bỏ qua"
    no, can = await _no_va_can(pool, v)
    assert no == 0
    assert can["chua_vao_so"]["luot_dau_ky_hong"] == 1
    assert (can["khop"], can["tinh_trang"]) == (False, "CHUA_DU")
    monkeypatch.undo()
    assert not await dau_ky.nap_mot_vong(pool)
    no, can = await _no_va_can(pool, v)
    assert (no, can["chua_vao_so"]["luot_dau_ky_hong"]) == (500_000, 0)


async def test_ky_vat_qua_ngay_bat_so_khong_bao_lech_gia(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    """Tháng đầu lên prod: khách trả tiền TRƯỚC giờ bật sổ thì có tiền mà không có
    dòng doanh thu — không phải lỗi, màn phải nói rõ chứ không báo lệch."""
    ca, ma = await _ca(pool, sa=500)
    v, o, _ = await _luot(pool, ca, ma, "nghia_vu")
    await _lam_xong(pool, ca, o["sa"])
    await _thu(pool, ca, v)
    await pool.execute(
        "UPDATE event_delivery SET status = 'DONE', processed_at = now()"
        " WHERE consumer = ANY($1::text[]) AND status <> 'DONE'",
        [SO_DOANH_THU, SO_NGHIA_VU],
    )
    await _bat_so_bay_gio(pool)
    while await dau_ky.nap_mot_vong(pool):
        pass
    tu = dt.datetime.combine(hom_nay_vn(), dt.time(0), CLINIC_TZ)
    den = tu + dt.timedelta(days=1)
    async with pool.acquire() as conn:
        pid = str(
            await conn.fetchval(
                "SELECT clinic_patient_id FROM visit WHERE visit_id = $1::uuid", v
            )
        )
        moc = await conn.fetchval(
            "SELECT bat_dau FROM tai_chinh_moc WHERE clinic_id = $1::uuid", CLINIC
        )
        # Cân thô cả ngày thì khách này "lệch" đúng số đã trả trước giờ bật sổ…
        assert (await lech_cac_khach(conn, CLINIC, tu=tu, den=den))[pid] == 500_000
        # … cân từ lúc bật sổ thì không, và kỳ có phần trước mốc trả giờ bật sổ.
        assert pid not in await lech_tu_moc(conn, CLINIC, tu=tu, den=den)
        kq = await tong_hop_ky(conn, CLINIC, tu=tu, den=den)
        assert kq["so_tu"] == moc
        assert pid not in {k["khach_id"] for k in kq["can"]["khach_lech"]}
        # Kỳ nằm trọn trước mốc: không có gì để cân. Kỳ sau mốc: không cần ghi chú.
        truoc = tu - dt.timedelta(days=2)
        assert await lech_tu_moc(conn, CLINIC, tu=truoc, den=tu) == {}
        sau = await tong_hop_ky(conn, CLINIC, tu=den, den=den + dt.timedelta(days=1))
        assert sau["so_tu"] is None


async def test_chua_nap_xong_thi_hai_so_cho(pool: asyncpg.Pool) -> None:  # noqa: F811
    await _bat_so_bay_gio(pool)
    ben = ["cong_no", SO_DOANH_THU, SO_NGHIA_VU]
    chay, con = await dau_ky.loc_ben_nhan(pool, ben, False)
    assert (chay, con) == (ben, False)  # đã báo xong thì không đọc lại mốc
    async with pool.acquire() as conn:
        await conn.execute(dau_ky._MO_SQL)
    # Lô 1 lượt: còn lượt khác → hai sổ vẫn phải chờ.
    if await dau_ky.nap_mot_vong(pool, so_luot=1):
        goc = dau_ky.LUOT_MOI_VONG
        dau_ky.LUOT_MOI_VONG = 1
        try:
            chay, con = await dau_ky.loc_ben_nhan(pool, ben, True)
        finally:
            dau_ky.LUOT_MOI_VONG = goc
        if con:
            assert chay == ["cong_no"]
    while await dau_ky.nap_mot_vong(pool):
        pass
    assert await dau_ky.loc_ben_nhan(pool, ben, True) == (ben, False)
