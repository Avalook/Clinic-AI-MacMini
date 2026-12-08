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

from clinicai.api.exceptions import ConflictError, ValidationError
from clinicai.core.clock import hom_nay_vn
from clinicai.services import kiem_ke_ca_service as kk
from clinicai.services.kiem_ke import lan
from clinicai.services.kiem_ke.bao_cao import kiem_trong_khoang
from clinicai.services.kiem_ke.danh_sach import danh_sach_lan
from tests.kiem_ca_cu import mo_phieu_cu, sua_so_dem
from tests.services.test_kho_quay_db import Co, _nhap_kho, co  # noqa: F401
from tests.services.test_kiem_ke_ca_db import _chot, _dem, _thuoc_co_ton, _ton
from tests.services.test_tien_thuoc_cp1_db import q  # noqa: F401

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

D = Decimal


async def _lan(co: Co, **dem: Any) -> str:
    """Mở lần kiểm kê (lý do kiểm lại — luật từ lần 2), đếm, chốt — trả mã lần."""
    pid = str((await lan.mo_lan(co.q.pool, identity=co.ds, ghi_chu="kiểm lại"))["id"])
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
    # Chốt rồi thì mở lần mới — hôm nay đã có lần chốt nên phải ghi lý do (Tuyền
    # 08/12: mỗi lần là một lần kiểm có lý do; lần 1 trong ngày không cần).
    with pytest.raises(ValidationError, match="lý do"):
        await lan.mo_lan(co.q.pool, identity=co.ds, ghi_chu="  ")
    assert (
        await co.q.pool.fetchval(  # không để lại lần nháp nào
            "SELECT count(*) FROM kiem_ke_ca WHERE location_id = $1::uuid", co.loc
        )
        == 1
    )
    c = await lan.mo_lan(co.q.pool, identity=co.ds, ghi_chu="lần trước đếm sót kệ 2")
    assert c["id"] != a["id"] and c["moi_mo"] is True
    assert c["ghi_chu"] == "lần trước đếm sót kệ 2"
    # Đang có lần nháp thì bấm lại (không lý do) chỉ mở tiếp đúng lần đó.
    assert (await lan.mo_lan(co.q.pool, identity=co.ds))["id"] == c["id"]
    ds = {r["id"]: r["ghi_chu"] for r in await danh_sach_lan(co.q.pool, identity=co.ds)}
    assert ds[c["id"]] == "lần trước đếm sót kệ 2"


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
    sua = await sua_so_dem(co.q.pool, identity=co.ds, phieu_id=goc, ly_do="nhầm")
    await _dem(co, sua["id"], **{a: 9})
    await _chot(co, sua["id"])
    p = await _lan(co)
    kq = await lan.chep_lan_gan_nhat(co.q.pool, identity=co.ds, phieu_id=p)
    assert kq["chep"]["nguon_id"] == sua["id"]
    assert [d["dem"] for d in kq["dong"]] == [D(9)]


# ── Báo cáo: đầu / cuối ngày theo lần, theo từng thuốc ───────────────────


async def _lan_hom_qua(co: Co, **dem: Any) -> str:
    """Lần kiểm kê của hôm qua (giả lập ★ ngày trước): dời ngày khi còn nháp."""
    pid = str((await lan.mo_lan(co.q.pool, identity=co.ds, ghi_chu="x"))["id"])
    await _dem(co, pid, **dem)
    await co.q.pool.execute(
        "UPDATE kiem_ke_ca SET ngay = ngay - 1 WHERE id = $1::uuid", pid
    )
    await _chot(co, pid)
    return pid


async def test_dau_ngay_la_sao_hom_truoc_khong_phai_lan_som_nhat(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 10)
    mot = await _lan(co, **{a: 8})
    k = await _bao_cao(co)
    x = k[(a, "viên", "CUOI")]
    assert (x["dem"], x["lech"], x["phieu_id"], x["theo_lan"]) == (
        D(8),
        D(-2),
        mot,
        True,
    )
    assert (a, "viên", "DAU") not in k  # một lần hôm nay KHÔNG vừa đầu vừa cuối
    pid = await _lan_hom_qua(co, **{a: 8})
    k = await _bao_cao(co)
    assert k[(a, "viên", "DAU")]["phieu_id"] == pid  # một lần hôm nay → ★ hôm qua
    assert k[(a, "viên", "DAU")]["dem"] == D(8)
    nay = await _lan(co, **{a: 7})  # kiểm lại → hôm nay có 2 lần
    k = await _bao_cao(co)
    assert k[(a, "viên", "DAU")]["phieu_id"] == pid  # vẫn ★ hôm qua, không lần 1
    assert k[(a, "viên", "CUOI")]["phieu_id"] == nay
    n = await lan.nhac_kiem_ke(co.q.pool, identity=co.ds)
    assert n["dau_ngay"] == hom_nay_vn() - timedelta(days=1)
    assert n["dau_ngay_luc"] is not None


async def test_nhieu_lan_cuoi_la_lan_chot_sau_theo_tung_thuoc(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 10)
    b, _ = await _thuoc_co_ton(co, 6)
    l1 = await _lan(co, **{a: 10, b: 6})
    l2 = await _lan(co, **{a: 9})  # lần sau chỉ đếm một phần
    k = await _bao_cao(co)
    assert k[(a, "viên", "CUOI")]["phieu_id"] == l2
    assert k[(a, "viên", "CUOI")]["dem"] == D(9)
    assert k[(b, "viên", "CUOI")]["phieu_id"] == l1
    # Hai lần trong ngày KHÔNG tự thành đầu ngày (lần 2 thường là kiểm lại).
    assert (a, "viên", "DAU") not in k
    assert (b, "viên", "DAU") not in k


async def test_kiem_lai_bao_cao_lech_so_voi_so_khong_so_voi_lan_truoc(co: Co) -> None:
    # Ví dụ Tuyền duyệt 08/12: sổ 10, lần 1 đếm nhầm 8 (−2, sổ về 8), lần 2 đếm lại 9.
    a, _ = await _thuoc_co_ton(co, 10)
    await _lan(co, **{a: 8})
    l2 = await _lan(co, **{a: 9})
    assert await _ton(co, a) == 9
    x = (await _bao_cao(co))[(a, "viên", "CUOI")]
    assert (x["phieu_id"], x["dem"], x["lech"]) == (l2, D(9), D(-1))  # không +1
    ds = {
        r["id"]: r["lech_so_voi"]
        for r in await danh_sach_lan(co.q.pool, identity=co.ds)
    }
    assert ds[l2] == "Lần 1"  # màn ghi rõ +1 trên lần 2 là so với lần 1


# ── ★ Dùng lại số lần này ────────────────────────────────────────────────


async def test_dung_lai_lan_cu_thanh_sao_ton_tinh_tai_luc_dem(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 8)
    l1 = await _lan(co, **{a: 7})  # lệch −1 → 7
    l2 = await _lan(co, **{a: 8})  # lần 2 lệch +1 → 8
    await _nhap_kho(co, a, 3)  # nhập sau lần 2 → 11
    assert await _ton(co, a) == 11
    p = await _lan(co)
    kq = await lan.chep_lan_gan_nhat(co.q.pool, identity=co.ds, phieu_id=p, nguon_id=l1)
    assert kq["chep"]["nguon_id"] == l1 and kq["chep_tu_id"] == l1
    (d,) = kq["dong"]
    assert (d["dem"], d["chep_goc"], d["chep_chua_dem"]) == (D(7), D(7), True)
    (x,) = (await _chot(co, p))["dong"]
    assert x["chua_ap"] in (None, 0)  # lần chốt trước KHÔNG chặn ★ mới
    assert await _ton(co, a) == 10  # 7 đếm ở lần 1 + 3 nhập sau
    ds = {r["id"]: r for r in await danh_sach_lan(co.q.pool, identity=co.ds)}
    assert ds[p]["la_cuoi_ngay"] and ds[p]["chep_tu_id"] == l1
    assert ds[l1]["dung_lai_duoc"] and not ds[p]["dung_lai_duoc"]
    for cu in (l1, l2):  # hoàn tác chỉ được lần mới nhất — cả lần nguồn lẫn lần 2
        with pytest.raises(ConflictError):
            await kk.hoan_tac_dieu_chinh(co.q.pool, identity=co.ds, phieu_id=cu)


async def test_ban_sua_khong_thanh_lan_kiem_sau_cua_chinh_lan_do(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 10)
    goc = await _lan(co, **{a: 10})
    sua = await sua_so_dem(co.q.pool, identity=co.ds, phieu_id=goc, ly_do="nhầm")
    await _dem(co, sua["id"], **{a: 9})
    await _chot(co, sua["id"])  # bản sửa thường, chốt muộn hơn lần gốc
    async with co.q.pool.acquire() as conn:
        moc = await conn.fetchval(
            "SELECT dem_luc FROM kiem_ke_ca_dong WHERE kiem_ke_ca_id = $1::uuid", goc
        )
        for pid in (goc, sua["id"]):
            assert not await kk._co_kiem_sau(conn, co.ds, pid, a, "viên", moc)
        l2 = await _lan(co, **{a: 9})
        assert await kk._co_kiem_sau(conn, co.ds, sua["id"], a, "viên", moc)
        assert not await kk._co_kiem_sau(conn, co.ds, l2, a, "viên", moc)


async def test_dung_lai_chan_nhap_co_so_va_lan_ngay_khac(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 8)
    hq = await _lan_hom_qua(co, **{a: 8})
    l1 = await _lan(co, **{a: 8})
    p = await _lan(co)
    await _dem(co, p, **{a: 5})
    with pytest.raises(ConflictError, match="đã có số"):
        await lan.chep_lan_gan_nhat(co.q.pool, identity=co.ds, phieu_id=p, nguon_id=l1)
    await _dem(co, p, **{a: None})
    with pytest.raises(ConflictError, match="trong hôm nay"):
        await lan.chep_lan_gan_nhat(co.q.pool, identity=co.ds, phieu_id=p, nguon_id=hq)


async def test_chep_go_khac_la_do_go_lai_dung_so_van_xanh(co: Co) -> None:
    a, _ = await _thuoc_co_ton(co, 8)
    b, _ = await _thuoc_co_ton(co, 4)
    await _lan(co, **{a: 8, b: 4})
    p = await _lan(co)
    await lan.chep_lan_gan_nhat(co.q.pool, identity=co.ds, phieu_id=p)
    kq = await _dem(co, p, **{a: 6, b: 4})
    theo = {d["drug_catalog_id"]: d for d in kq["dong"]}
    assert (theo[a]["chep_goc"], theo[a]["chep_chua_dem"]) == (D(8), False)
    assert (theo[b]["chep_goc"], theo[b]["chep_chua_dem"]) == (D(4), True)
    await _chot(co, p)
    tu_dem = await _lan(co)
    kq = await _dem(co, tu_dem, **{a: 8})
    assert kq["dong"][0]["chep_goc"] is None  # không chép thì không tô màu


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
        await sua_so_dem(co.q.pool, identity=co.ds, phieu_id=l2, ly_do="x")
    with pytest.raises(ConflictError):  # lần cũ không hoàn tác được nữa
        await kk.hoan_tac_dieu_chinh(co.q.pool, identity=co.ds, phieu_id=l1)
    ds = {
        r["id"]: (r["lan_thu"], r["nhan_lan"], r["co_the_hoan_tac"])
        for r in await danh_sach_lan(co.q.pool, identity=co.ds)
    }  # màn đọc đúng câu trả lời mà hoan_tac_dieu_chinh dùng
    assert ds[l1] == (1, None, False)
    assert ds[l2] == (2, "★ Cuối ngày", True)
    sua = await sua_so_dem(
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
    sua3 = await sua_so_dem(co.q.pool, identity=co.ds, phieu_id=sua["id"], ly_do="y")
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
