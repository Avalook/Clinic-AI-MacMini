"""Lần kiểm kê: mở lần (lý do từ lần 2 trong ngày), chép số lần gần nhất, nhắc."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import asyncpg
from pydantic import BaseModel

from clinicai.api.exceptions import ConflictError, ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import CLINIC_TZ, doc_ngay_xem, hom_nay_vn
from clinicai.services.kiem_ca_theo_lo import chep_lo_ca_truoc
from clinicai.services.kiem_ke.chep import sua_tong
from clinicai.services.kiem_ke_ca_service import (
    _co_so,
    _doc_phieu,
    _doc_uuid,
    _khoa_phieu_nhap,
    ca_cua_gio,
)
from clinicai.services.pharmacy_service import ghi_nhat_ky

_NHAP_SQL = """
    SELECT id::text AS id, ngay FROM public.kiem_ke_ca
     WHERE clinic_id = $1::uuid AND location_id = $2::uuid AND loai = 'KIEM_KE'
       AND trang_thai = 'NHAP' AND phieu_truoc_id IS NULL
       FOR UPDATE
"""


async def mo_lan(
    pool: asyncpg.Pool,
    *,
    identity: StaffIdentity,
    loai: Any = None,
    ghi_chu: str | None = None,
) -> dict[str, Any]:
    """Bấm "Kiểm kê": mở lần mới, hoặc trả lại lần đang nháp của cơ sở (mỗi cơ sở MỘT
    lần nháp — UNIQUE ở Postgres, hai người bấm cùng lúc nhận cùng một phiếu).

    Ngày / ca của lần = lúc mở. Lần đếm dở của ngày trước (không chốt) bị BỎ rồi mở
    lần mới cho hôm nay — Tuyền 09/12: hôm qua không chốt = hôm qua chưa kiểm kê, không
    bắt quay về hôm qua để chốt. Lần dở chỉ là số đang gõ (chưa đổi tồn); nhật ký giữ
    ngày + số dòng đã bỏ, ``bo_do_ngay`` để màn nói rõ.

    Lý do (`ghi_chu`, Tuyền 08/12): mỗi lần là một lần kiểm; hôm nay đã có lần chốt
    thì lần MỚI phải ghi lý do kiểm lại. Lần 1 trong ngày không cần."""
    if str(loai or "KIEM_KE").strip().upper() != "KIEM_KE":  # tab cũ chưa tải lại
        raise ConflictError("Kiểm đầu / cuối ca đã gộp thành Kiểm kê — tải lại trang.")
    co_so = _co_so(identity)
    ghi = (ghi_chu or "").strip()[:500] or None
    async with pool.acquire() as conn, conn.transaction():
        settings = await conn.fetchval(
            "SELECT settings FROM clinic WHERE id = $1::uuid", identity.clinic_id
        )
        bay_gio = await conn.fetchval("SELECT now()")
        hom_nay: date = bay_gio.astimezone(CLINIC_TZ).date()
        ca = ca_cua_gio(bay_gio, settings)
        bo_do_ngay = await _bo_lan_do_ngay_truoc(conn, identity, hom_nay)
        pid = await conn.fetchval(
            "INSERT INTO public.kiem_ke_ca (clinic_id, location_id, ngay, ca, loai,"
            " ghi_chu, tao_boi) VALUES ($1::uuid, $2::uuid, $3, $4, 'KIEM_KE', $5,"
            " $6::uuid) ON CONFLICT (location_id) WHERE loai = 'KIEM_KE'"
            " AND trang_thai = 'NHAP' AND phieu_truoc_id IS NULL"
            " DO NOTHING RETURNING id::text",
            identity.clinic_id,
            co_so,
            hom_nay,
            ca,
            ghi,
            identity.staff_id,
        )
        moi = pid is not None
        if moi and ghi is None and await _da_kiem_hom_nay(conn, identity, hom_nay):
            raise ValidationError(  # giao dịch huỷ — không để lại lần nháp
                "Hôm nay đã kiểm kê — ghi lý do kiểm lại (vd: lần trước đếm sai)."
            )
        if pid is None:
            cu = await conn.fetchrow(_NHAP_SQL, identity.clinic_id, co_so)
            if cu is None:  # lần nháp vừa được chốt giữa hai câu lệnh
                raise ConflictError("Lần kiểm vừa được chốt — bấm Kiểm kê lần nữa.")
            pid = cu["id"]
        if moi:
            await ghi_nhat_ky(
                conn,
                identity=identity,
                event_type="pharmacy.kiem_ke_ca_mo",
                aggregate_type="kiem_ke_ca",
                aggregate_id=pid,
                payload={"ngay": hom_nay.isoformat(), "ca": ca, "loai": "KIEM_KE"},
            )
        kq = await _doc_phieu(conn, identity, str(pid))
    return {**kq, "moi_mo": moi, "bo_do_ngay": bo_do_ngay}


async def _bo_lan_do_ngay_truoc(
    conn: asyncpg.Connection, identity: StaffIdentity, hom_nay: date
) -> date | None:
    """Xoá lần đếm dở (NHAP) của ngày trước — khoá dòng như mọi lệnh ghi lần nháp,
    nên tab còn tự lưu vào nó chờ rồi nhận 404 "Không tìm thấy phiếu".
    Trả ngày đã bỏ."""
    cu = await conn.fetchrow(
        "SELECT id::text AS id, ngay FROM public.kiem_ke_ca WHERE clinic_id = $1::uuid"
        " AND location_id = $2::uuid AND loai = 'KIEM_KE' AND trang_thai = 'NHAP'"
        " AND phieu_truoc_id IS NULL AND ngay < $3 FOR UPDATE",
        identity.clinic_id,
        _co_so(identity),
        hom_nay,
    )
    if cu is None:
        return None
    so_dong = await conn.fetchval(
        "WITH x AS (DELETE FROM public.kiem_ke_ca_dong WHERE kiem_ke_ca_id = $1::uuid"
        " RETURNING 1) SELECT count(*) FROM x",
        cu["id"],
    )
    await conn.execute("DELETE FROM public.kiem_ke_ca WHERE id = $1::uuid", cu["id"])
    await ghi_nhat_ky(
        conn,
        identity=identity,
        event_type="pharmacy.kiem_ke_ca_bo_do",
        aggregate_type="kiem_ke_ca",
        aggregate_id=cu["id"],
        payload={"ngay": cu["ngay"].isoformat(), "so_dong": int(so_dong)},
    )
    return cu["ngay"]  # type: ignore[no-any-return]


async def _da_kiem_hom_nay(
    conn: asyncpg.Connection, identity: StaffIdentity, hom_nay: date
) -> bool:
    return bool(
        await conn.fetchval(
            "SELECT 1 FROM public.kiem_ke_ca WHERE clinic_id = $1::uuid AND"
            " location_id = $2::uuid AND ngay = $3 AND loai = 'KIEM_KE'"
            " AND phieu_truoc_id IS NULL AND trang_thai = 'CHOT' LIMIT 1",
            identity.clinic_id,
            _co_so(identity),
            hom_nay,
        )
    )


_KHONG_PHIEU = "00000000-0000-0000-0000-000000000000"  # `$3` khi chưa có lần đang đếm

#: Lần chốt gần nhất theo GIỜ CHỐT của lần gốc (mọi loại, cả cùng ca) — hoặc đúng
#: lần `$4` ("★ Dùng lại số lần này") — lấy bản chốt mới nhất của chuỗi bản sửa.
_NGUON_SQL = """
    WITH RECURSIVE goc AS (
        SELECT id FROM public.kiem_ke_ca
         WHERE clinic_id = $1::uuid AND location_id = $2::uuid AND id <> $3::uuid
           AND phieu_truoc_id IS NULL AND trang_thai = 'CHOT'
           AND ($4::uuid IS NULL OR id = $4::uuid)
         ORDER BY chot_luc DESC LIMIT 1
    ), chuoi AS (
        SELECT id, 1 AS bac FROM goc
        UNION ALL
        SELECT n.id, c.bac + 1 FROM chuoi c
          JOIN public.kiem_ke_ca n ON n.phieu_truoc_id = c.id
         WHERE n.trang_thai = 'CHOT'
    )
    SELECT k.id::text AS id, k.loai, k.chot_luc, k.ngay,
           (SELECT count(*) FROM public.kiem_ke_ca_dong d
             WHERE d.kiem_ke_ca_id = k.id) AS so_dong
      FROM chuoi JOIN public.kiem_ke_ca k ON k.id = chuoi.id
     ORDER BY chuoi.bac DESC LIMIT 1
"""


async def chep_lan_gan_nhat(
    pool: asyncpg.Pool,
    *,
    identity: StaffIdentity,
    phieu_id: Any,
    nguon_id: Any = None,
) -> dict[str, Any]:
    """ "Chép số lần kiểm gần nhất" vào lần đang nháp. Dòng đã gõ tay GIỮ NGUYÊN, và
    máy chủ nói rõ đã chép bao nhiêu / giữ bao nhiêu / từ lần nào (08/12: nút cũ
    chép im lặng nên nhân viên bấm 81 lần vì tưởng không chạy). Số chép mang giờ
    chốt của lần nguồn — thuốc đi sau đó là phát sinh, không phải lệch.

    `nguon_id` = "★ Dùng lại số lần này": chép NGUYÊN lần ấy (cùng ngày, lần đang
    nháp phải còn trống) để chốt lại thành ★ — tồn tính theo số lần ấy tại lúc đếm."""
    pid = _doc_uuid(phieu_id, "Mã phiếu")
    nguon_chon = _doc_uuid(nguon_id, "Lần dùng lại") if nguon_id else None
    co_so = _co_so(identity)
    async with pool.acquire() as conn, conn.transaction():
        p = await _khoa_phieu_nhap(conn, identity, pid)
        if p["phieu_truoc_id"]:
            raise ConflictError("Bản sửa chỉ sửa số đếm gốc, không chép lần khác.")
        nguon = await conn.fetchrow(
            _NGUON_SQL, identity.clinic_id, co_so, pid, nguon_chon
        )
        if nguon is None:
            raise ConflictError("Chưa có lần kiểm kê nào đã chốt để chép số.")
        if nguon_chon:
            await _kiem_dung_lai(conn, p, nguon)
        ket = await conn.execute(
            "INSERT INTO public.kiem_ke_ca_dong (clinic_id, kiem_ke_ca_id,"
            " drug_catalog_id, don_vi, dem, dem_luc) SELECT d.clinic_id, $2::uuid,"
            " d.drug_catalog_id, d.don_vi, d.dem, k.chot_luc"
            " FROM public.kiem_ke_ca_dong d JOIN public.kiem_ke_ca k"
            " ON k.id = d.kiem_ke_ca_id WHERE d.kiem_ke_ca_id = $1::uuid"
            " ON CONFLICT (kiem_ke_ca_id, drug_catalog_id, don_vi) DO NOTHING",
            nguon["id"],
            pid,
        )
        da_chep = int(str(ket).split()[-1])
        await chep_lo_ca_truoc(conn, nguon["id"], pid)
        await sua_tong(conn, nguon["id"], pid)
        await conn.execute(
            "UPDATE public.kiem_ke_ca SET dung_so_ca_truoc = true,"
            " chep_tu_id = $2::uuid WHERE id = $1::uuid",
            pid,
            nguon["id"],
        )
        kq = await _doc_phieu(conn, identity, pid)
    return {
        **kq,
        "chep": {
            "da_chep": da_chep,
            "giu_tay": int(nguon["so_dong"]) - da_chep,
            "nguon_id": nguon["id"],
            "nguon_loai": nguon["loai"],
            "nguon_chot_luc": nguon["chot_luc"],
        },
    }


async def _kiem_dung_lai(
    conn: asyncpg.Connection, p: asyncpg.Record, nguon: asyncpg.Record
) -> None:
    """Dùng lại số chỉ cho lần kiểm kê CÙNG NGÀY, vào lần nháp còn trống (chép đè
    lên số đang gõ dở thì lẫn hai lần đếm)."""
    if nguon["loai"] != "KIEM_KE" or nguon["ngay"] != p["ngay"]:
        raise ConflictError("Chỉ dùng lại được số của lần kiểm kê trong hôm nay.")
    if await conn.fetchval(
        "SELECT 1 FROM public.kiem_ke_ca_dong WHERE kiem_ke_ca_id = $1::uuid LIMIT 1",
        p["id"],
    ):
        raise ConflictError(
            "Lần đang đếm đã có số — chốt lần đó, hoặc xoá hết số rồi dùng lại."
        )


class NhacKiemKe(BaseModel):
    """Hợp đồng cửa `GET /pharmacy/kiem-ke-ca/nhac` — nhắc, KHÔNG chặn bán.
    Cuối ngày = lần chốt muộn nhất trong ngày (★, `lan_cuoi_luc`); đầu ngày = ★ của
    ngày gần nhất trước đó (`dau_ngay`, `dau_ngay_luc`) — máy tự lấy, không gắn tay."""

    ngay: str
    so_lan: int
    chua_kiem: bool
    lan_cuoi_luc: datetime | None
    dau_ngay: date | None = None
    dau_ngay_luc: datetime | None = None
    # Nút "Chép số …" chép từ đâu — đúng nguồn `chep_lan_gan_nhat` (lần chốt mới nhất).
    nguon_chep_luc: datetime | None = None
    nguon_chep_ngay: date | None = None
    # Ngày liền trước ngày đang xem không có lần chốt nào = "Ngày … chưa kiểm kê".
    ngay_truoc_chua_kiem: date | None = None


async def nhac_kiem_ke(
    pool: asyncpg.Pool, *, identity: StaffIdentity, ngay: Any = None
) -> dict[str, Any]:
    """Ngày rác → hôm nay, không ném (đường đọc)."""
    d = doc_ngay_xem(ngay) or hom_nay_vn()
    hom_truoc = d - timedelta(days=1)
    async with pool.acquire() as conn:
        dau = await conn.fetchrow(
            "SELECT ngay, chot_luc FROM public.kiem_ke_ca WHERE clinic_id = $1::uuid"
            " AND location_id = $2::uuid AND phieu_truoc_id IS NULL"
            " AND trang_thai = 'CHOT' AND loai IN ('KIEM_KE', 'CUOI') AND ngay < $3"
            " ORDER BY ngay DESC, chot_luc DESC LIMIT 1",
            identity.clinic_id,
            _co_so(identity),
            d,
        )
        r = await conn.fetchrow(
            """
            SELECT count(*) AS so_lan, max(chot_luc) AS lan_cuoi_luc
              FROM public.kiem_ke_ca
             WHERE clinic_id = $1::uuid AND location_id = $2::uuid
               AND phieu_truoc_id IS NULL AND trang_thai = 'CHOT'
               AND loai IN ('KIEM_KE', 'DAU', 'CUOI')
               AND (ngay = $3
                    OR (chot_luc AT TIME ZONE 'Asia/Ho_Chi_Minh')::date = $3)
            """,
            identity.clinic_id,
            _co_so(identity),
            d,
        )
        nguon = await conn.fetchrow(
            _NGUON_SQL, identity.clinic_id, _co_so(identity), _KHONG_PHIEU, None
        )
    return {
        "nguon_chep_luc": nguon["chot_luc"] if nguon else None,
        "nguon_chep_ngay": nguon["ngay"] if nguon else None,
        "ngay": d.isoformat(),
        "so_lan": int(r["so_lan"]),
        "chua_kiem": int(r["so_lan"]) == 0,
        "lan_cuoi_luc": r["lan_cuoi_luc"],
        "dau_ngay": dau["ngay"] if dau else None,
        "dau_ngay_luc": dau["chot_luc"] if dau else None,
        "ngay_truoc_chua_kiem": None if dau and dau["ngay"] >= hom_truoc else hom_truoc,
    }


# "Sửa số đếm" (thêm bản sửa cho lần đã chốt) đã đóng 08/12/2026 — Tuyền: sai thì kiểm
# lần mới, có lý do. Bản sửa cũ vẫn nằm trong dữ liệu và vẫn được đọc / chốt đúng
# (`kiem_ca_ban_sua`); test dựng chúng bằng `tests/kiem_ca_cu.sua_so_dem`.
