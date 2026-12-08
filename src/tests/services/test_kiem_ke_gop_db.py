"""Kiểm kê gộp (Tuyền 08/12/2026, docs/KE-HOACH-KIEM-KE-GOP.md) — ca biên.

Một lần nháp mỗi cơ sở · nháp qua đêm · chép số lần gần nhất có báo kết quả · một
lần/ngày vừa đầu vừa cuối · theo từng thuốc · ngày cũ giữ cách tính cũ · sửa lần cũ
khi đã có lần sau = chỉ ghi số (không đổi tồn, không khoá).
"""

# ruff: noqa: F811 — fixture q / co được import từ CP1 / G7.
from __future__ import annotations

import asyncio
from datetime import timedelta
from decimal import Decimal
from typing import Any

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError
from clinicai.core.clock import hom_nay_vn
from clinicai.services import kiem_ke_ca_service as kk
from clinicai.services.kiem_ke import lan
from clinicai.services.kiem_ke.bao_cao import kiem_trong_khoang
from clinicai.services.kiem_ke.danh_sach import danh_sach_lan
from tests.kiem_ca_cu import mo_phieu_cu
from tests.services.test_kho_quay_db import Co, co  # noqa: F401
from tests.services.test_kiem_ke_ca_db import _chot, _dem, _thuoc_co_ton, _ton
from tests.services.test_tien_thuoc_cp1_db import q  # noqa: F401

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

D = Decimal


async def _lan(co: Co, **dem: Any) -> str:
    """Mở lần kiểm kê, đếm, chốt — trả mã lần."""
    pid = str((await lan.mo_lan(co.q.pool, identity=co.ds))["id"])
    if dem:
        await _dem(co, pid, **dem)
        await _chot(co, pid)
    return pid


async def _bao_cao(co: Co) -> dict[tuple[str, str, str], dict[str, Any]]:
    hn = hom_nay_vn()
    async with co.q.pool.acquire() as conn:
        return await kiem_trong_khoang(
            conn, clinic_id=co.ds.clinic_id, location_id=co.loc, tu_ngay=hn, den_ngay=hn
        )


# ── Mở lần ───────────────────────────────────────────────────────────────


async def test_hai_nguoi_bam_cung_luc_chi_mot_lan_nhap(co: Co) -> None:
    a, b = await asyncio.gather(
        lan.mo_lan(co.q.pool, identity=co.ds), lan.mo_lan(co.q.pool, identity=co.ds)
    )
    assert a["id"] == b["id"] and {a["moi_mo"], b["moi_mo"]} == {True, False}
    assert a["loai"] == "KIEM_KE" and a["ngay"] == hom_nay_vn()
    with pytest.raises(asyncpg.UniqueViolationError):  # ép ở Postgres
        await co.q.pool.execute(
            "INSERT INTO kiem_ke_ca (clinic_id, location_id, ngay, ca, loai, tao_boi)"
            " SELECT clinic_id, location_id, ngay, ca, loai, tao_boi FROM kiem_ke_ca"
            " WHERE id = $1::uuid",
            a["id"],
        )
    drug, _ = await _thuoc_co_ton(co)
    await _dem(co, a["id"], **{drug: 10})
    await _chot(co, a["id"])
    c = await lan.mo_lan(co.q.pool, identity=co.ds)  # chốt rồi thì mở lần mới
    assert c["id"] != a["id"] and c["moi_mo"] is True


async def test_tab_cu_mo_dau_cuoi_ca_bi_tu_choi_khong_ghi(co: Co) -> None:
    for loai in ("DAU", "CUOI", "DOT_XUAT", "rác"):
        with pytest.raises(ConflictError, match="tải lại trang"):
            await lan.mo_lan(co.q.pool, identity=co.ds, loai=loai)
    assert not await co.q.pool.fetchval(
        "SELECT count(*) FROM kiem_ke_ca WHERE location_id = $1::uuid", co.loc
    )


async def test_nhap_qua_dem_trong_thi_doi_sang_hom_nay_co_so_thi_giu(co: Co) -> None:
    hom_qua = hom_nay_vn() - timedelta(days=1)
    p = await lan.mo_lan(co.q.pool, identity=co.ds)
    await co.q.pool.execute(
        "UPDATE kiem_ke_ca SET ngay = $2, tao_luc = now() - interval '1 day'"
        " WHERE id = $1::uuid",
        p["id"],
        hom_qua,
    )
    lai = await lan.mo_lan(co.q.pool, identity=co.ds)
    assert lai["id"] == p["id"] and lai["ngay"] == hom_nay_vn()
    assert lai["nhap_ngay_cu"] is False
    drug, _ = await _thuoc_co_ton(co)
    await _dem(co, p["id"], **{drug: 9})
    await co.q.pool.execute(
        "UPDATE kiem_ke_ca SET ngay = $2 WHERE id = $1::uuid", p["id"], hom_qua
    )
    giu = await lan.mo_lan(co.q.pool, identity=co.ds)
    assert giu["id"] == p["id"] and giu["ngay"] == hom_qua  # không xoá số đã gõ
    assert giu["nhap_ngay_cu"] is True and len(giu["dong"]) == 1


# ── Chép số lần gần nhất ─────────────────────────────────────────────────


async def test_chep_lan_gan_nhat_cung_ca_giu_so_go_tay_va_bao_ket_qua(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 10)
    b, _ = await _thuoc_co_ton(co, 5)
    moi = await _lan(co)
    with pytest.raises(ConflictError, match="Chưa có lần"):
        await lan.chep_lan_gan_nhat(co.q.pool, identity=co.ds, phieu_id=moi)
    await _dem(co, moi, **{a: 10, b: 5})
    await _chot(co, moi)
    sau = await _lan(co, **{a: 10, b: 4})  # lần sau, CÙNG ca — nguồn phải là lần này
    p = await _lan(co)
    await _dem(co, p, **{a: 7})  # gõ tay trước khi bấm
    kq = await lan.chep_lan_gan_nhat(co.q.pool, identity=co.ds, phieu_id=p)
    assert kq["chep"]["nguon_id"] == sau
    assert (kq["chep"]["da_chep"], kq["chep"]["giu_tay"]) == (1, 1)
    assert {d["drug_catalog_id"]: d["dem"] for d in kq["dong"]} == {a: 7, b: 4}
    assert kq["chep_tu_id"] == sau
    lai = await lan.chep_lan_gan_nhat(co.q.pool, identity=co.ds, phieu_id=p)
    assert (lai["chep"]["da_chep"], lai["chep"]["giu_tay"]) == (
        0,
        2,
    )  # nói rõ, không im


async def test_chep_khong_tinh_lai_dieu_chinh_cua_lan_nguon(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 10)
    cuoi = await mo_phieu_cu(co.q.pool, identity=co.ds, ca="SANG", loai="CUOI")
    await _dem(co, cuoi["id"], **{a: 8})
    await _chot(co, cuoi["id"])
    assert await _ton(co, a) == 8
    p = await _lan(co)
    await lan.chep_lan_gan_nhat(co.q.pool, identity=co.ds, phieu_id=p)
    (d,) = (await _chot(co, p))["dong"]
    assert d["lech"] == 0  # ADJUST của lần nguồn không bị coi là thuốc đi
    assert await _ton(co, a) == 8


async def test_chep_lay_ban_sua_moi_nhat_cua_lan_gan_nhat(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 10)
    goc = await _lan(co, **{a: 10})  # khớp, không điều chỉnh → sửa được ngay
    sua = await lan.sua_so_dem(co.q.pool, identity=co.ds, phieu_id=goc, ly_do="nhầm")
    await _dem(co, sua["id"], **{a: 9})
    await _chot(co, sua["id"])
    p = await _lan(co)
    kq = await lan.chep_lan_gan_nhat(co.q.pool, identity=co.ds, phieu_id=p)
    assert kq["chep"]["nguon_id"] == sua["id"]
    assert [d["dem"] for d in kq["dong"]] == [D(9)]


# ── Báo cáo: đầu / cuối ngày theo lần, theo từng thuốc ───────────────────


async def test_mot_lan_trong_ngay_vua_dau_vua_cuoi(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 10)
    pid = await _lan(co, **{a: 8})
    k = await _bao_cao(co)
    for loai in ("DAU", "CUOI"):
        x = k[(a, "viên", loai)]
        assert (x["dem"], x["lech"], x["phieu_id"], x["theo_lan"]) == (
            D(8),
            D(-2),
            pid,
            True,
        )


async def test_nhieu_lan_tinh_theo_tung_thuoc(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 10)
    b, _ = await _thuoc_co_ton(co, 6)
    l1 = await _lan(co, **{a: 10, b: 6})
    l2 = await _lan(co, **{a: 9})  # lần sau chỉ đếm một phần
    k = await _bao_cao(co)
    assert k[(a, "viên", "DAU")]["phieu_id"] == l1
    assert k[(a, "viên", "CUOI")]["phieu_id"] == l2
    assert k[(a, "viên", "CUOI")]["dem"] == D(9)
    assert k[(b, "viên", "DAU")]["phieu_id"] == k[(b, "viên", "CUOI")]["phieu_id"] == l1


async def test_ngay_cu_giu_cach_tinh_cu_va_ngay_chuyen_ghep_dung(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 10)
    dau = await mo_phieu_cu(
        co.q.pool, identity=co.ds, ngay=hom_nay_vn(), ca="SANG", loai="DAU"
    )
    await _dem(co, dau["id"], **{a: 10})
    await _chot(co, dau["id"])
    cuoi = await mo_phieu_cu(
        co.q.pool, identity=co.ds, ngay=hom_nay_vn(), ca="SANG", loai="CUOI"
    )
    await _dem(co, cuoi["id"], **{a: 9})
    await _chot(co, cuoi["id"])
    k = await _bao_cao(co)
    assert k[(a, "viên", "DAU")]["phieu_id"] == dau["id"]
    assert k[(a, "viên", "CUOI")]["phieu_id"] == cuoi["id"]
    assert not k[(a, "viên", "DAU")]["theo_lan"]
    moi = await _lan(co, **{a: 9})  # ngày chuyển: đầu giữ phiếu cũ, cuối là lần mới
    k = await _bao_cao(co)
    assert k[(a, "viên", "DAU")]["phieu_id"] == dau["id"]
    assert k[(a, "viên", "CUOI")]["phieu_id"] == moi


# ── Q2: sửa lần cũ khi đã có lần sau = chỉ ghi số ─────────────────────────


async def test_sua_lan_cu_da_co_lan_sau_chi_ghi_so_khong_doi_ton(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 10)
    l1 = await _lan(co, **{a: 8})  # lệch −2 → tồn về 8 ngay
    assert await _ton(co, a) == 8
    l2 = await _lan(co, **{a: 7})  # lần sau cũng lệch → tồn về 7
    with pytest.raises(ConflictError, match="Hoàn tác"):  # lần mới nhất: như cũ
        await lan.sua_so_dem(co.q.pool, identity=co.ds, phieu_id=l2, ly_do="x")
    with pytest.raises(ConflictError):  # lần cũ không hoàn tác được nữa
        await kk.hoan_tac_dieu_chinh(co.q.pool, identity=co.ds, phieu_id=l1)
    ds = {
        r["id"]: (r["lan_thu"], r["nhan_lan"], r["cach_sua"], r["co_the_hoan_tac"])
        for r in await danh_sach_lan(co.q.pool, identity=co.ds)
    }  # màn đọc đúng câu trả lời mà sua_so_dem / hoan_tac_dieu_chinh dùng
    assert ds[l1] == (1, "Đầu ngày", "CHI_GHI_SO", False)
    assert ds[l2] == (2, "Cuối ngày", "PHAI_HOAN_TAC", True)
    sua = await lan.sua_so_dem(
        co.q.pool, identity=co.ds, phieu_id=l1, ly_do="đếm sót 1 hộp"
    )
    assert sua["chi_ghi_so"] is True and sua["phien_ban"] == 2
    await _dem(co, sua["id"], **{a: 9})
    chot = await _chot(co, sua["id"])
    assert await _ton(co, a) == 7  # tồn giữ theo lần sau
    assert chot["dieu_chinh_luc"] is None
    (d,) = chot["dong"]
    assert d["chua_ap"] == d["lech"] and "chỉ ghi số" in d["chua_ap_ly_do"]
    # Bản sửa của bản chỉ-ghi-số cũng chỉ ghi số; lần sau vẫn hoàn tác được.
    sua3 = await lan.sua_so_dem(
        co.q.pool, identity=co.ds, phieu_id=sua["id"], ly_do="y"
    )
    assert sua3["chi_ghi_so"] is True and sua3["phien_ban"] == 3
    await kk.hoan_tac_dieu_chinh(co.q.pool, identity=co.ds, phieu_id=l2)
    assert await _ton(co, a) == 8


async def test_postgres_chan_ban_sua_sua_ton_lan_hai(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 10)
    l1 = await _lan(co, **{a: 8})  # đã điều chỉnh tồn, chưa hoàn tác
    with pytest.raises(asyncpg.CheckViolationError):  # bản sửa sửa tồn lần hai
        await co.q.pool.execute(
            "INSERT INTO kiem_ke_ca (clinic_id, location_id, ngay, ca, loai,"
            " tao_boi, phieu_truoc_id, phien_ban, ly_do_sua) SELECT clinic_id,"
            " location_id, ngay, ca, loai, tao_boi, id, 2, 'x' FROM kiem_ke_ca"
            " WHERE id = $1::uuid",
            l1,
        )
    with pytest.raises(asyncpg.CheckViolationError):  # cờ không đổi được về sau
        await co.q.pool.execute(
            "UPDATE kiem_ke_ca SET chi_ghi_so = true WHERE id = $1::uuid", l1
        )


# ── Nhắc ─────────────────────────────────────────────────────────────────


async def test_nhac_hom_nay_chua_kiem_khong_chan_ban(co: Co) -> None:
    n = await lan.nhac_kiem_ke(co.q.pool, identity=co.ds)
    assert n["chua_kiem"] is True and n["so_lan"] == 0
    rac = await lan.nhac_kiem_ke(co.q.pool, identity=co.ds, ngay="rác")
    assert rac["ngay"] == hom_nay_vn().isoformat()  # không ném
    a, _ = await _thuoc_co_ton(co)
    await _lan(co, **{a: 10})
    await _lan(co)  # đang nháp không tính
    n = await lan.nhac_kiem_ke(co.q.pool, identity=co.ds)
    assert n["chua_kiem"] is False and n["so_lan"] == 1
