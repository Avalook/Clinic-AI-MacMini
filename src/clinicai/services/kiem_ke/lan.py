"""Lần kiểm kê: mở lần, chép số lần gần nhất, nhắc, bản sửa (kể cả "chỉ ghi số")."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import asyncpg
from pydantic import BaseModel

from clinicai.api.exceptions import ConflictError, NotFoundError, ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.core.clock import CLINIC_TZ, doc_ngay_xem, hom_nay_vn
from clinicai.services.kiem_ca_ban_sua import chep_lo_ban_sua
from clinicai.services.kiem_ca_theo_lo import chep_lo_ca_truoc
from clinicai.services.kiem_ke_ca_service import (
    _co_so,
    _doc_phieu,
    _doc_uuid,
    _khoa_phieu_nhap,
    bi_kiem_sau_chan,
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

    Ngày / ca của lần = lúc mở. Lần nháp bỏ quên từ hôm trước: chưa đếm dòng nào thì
    dời sang hôm nay; đã có số thì GIỮ (không tự xoá số người đã gõ) và trả
    ``nhap_ngay_cu`` để màn nói "chốt hoặc xoá số rồi kiểm lại"."""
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
        nhap_ngay_cu = False
        if pid is None:
            cu = await conn.fetchrow(_NHAP_SQL, identity.clinic_id, co_so)
            if cu is None:  # lần nháp vừa được chốt giữa hai câu lệnh
                raise ConflictError("Lần kiểm vừa được chốt — bấm Kiểm kê lần nữa.")
            pid = cu["id"]
            if cu["ngay"] < hom_nay:
                trong = not await conn.fetchval(
                    "SELECT 1 FROM public.kiem_ke_ca_dong WHERE kiem_ke_ca_id ="
                    " $1::uuid LIMIT 1",
                    pid,
                )
                if trong:
                    await conn.execute(
                        "UPDATE public.kiem_ke_ca SET ngay = $2, ca = $3,"
                        " tao_luc = now() WHERE id = $1::uuid",
                        pid,
                        hom_nay,
                        ca,
                    )
                nhap_ngay_cu = not trong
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
    return {**kq, "moi_mo": moi, "nhap_ngay_cu": nhap_ngay_cu}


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


async def nhac_kiem_ke(
    pool: asyncpg.Pool, *, identity: StaffIdentity, ngay: Any = None
) -> dict[str, Any]:
    """Ngày rác → hôm nay, không ném (đường đọc)."""
    d = doc_ngay_xem(ngay) or hom_nay_vn()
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
    return {
        "ngay": d.isoformat(),
        "so_lan": int(r["so_lan"]),
        "chua_kiem": int(r["so_lan"]) == 0,
        "lan_cuoi_luc": r["lan_cuoi_luc"],
        "dau_ngay": dau["ngay"] if dau else None,
        "dau_ngay_luc": dau["chot_luc"] if dau else None,
    }


async def cach_sua(conn: asyncpg.Connection, identity: StaffIdentity, p: Any) -> str:
    """Phiếu đã chốt `p` thêm bản sửa theo cách nào — câu hỏi này chỉ trả lời ở đây
    (nút "Sửa số đếm" của màn đọc nó qua danh sách lần).
    THUONG: bản sửa chốt thì tồn theo nó · CHI_GHI_SO: tồn giữ theo lần kiểm sau ·
    PHAI_HOAN_TAC: còn điều chỉnh tồn mà chưa có lần kiểm sau — hoàn tác trước."""
    if p["chi_ghi_so"]:
        return "CHI_GHI_SO"
    if p["dieu_chinh_luc"] is not None and p["hoan_tac_luc"] is None:
        if await bi_kiem_sau_chan(conn, identity, str(p["id"])):
            return "CHI_GHI_SO"
        return "PHAI_HOAN_TAC"
    return "THUONG"


async def sua_so_dem(
    pool: asyncpg.Pool, *, identity: StaffIdentity, phieu_id: Any, ly_do: Any
) -> dict[str, Any]:
    """Thêm bản sửa có lý do; giữ nguyên số đếm và snapshot phiếu đã chốt (thêm, không
    ghi đè). Gọi lại trả bản sửa đang mở.

    Phiếu còn điều chỉnh tồn: chưa có lần kiểm sau thì phải hoàn tác trước (bản sửa
    đối chiếu cùng nền tồn gốc, không trừ tồn lần hai). Đã có lần kiểm sau chặn hoàn
    tác (Q2, Tuyền 08/12): vẫn cho thêm bản sửa nhưng CHỈ GHI SỐ — tồn giữ theo lần
    kiểm sau. Bản sửa của bản chỉ-ghi-số cũng chỉ ghi số (Postgres ép)."""
    pid = _doc_uuid(phieu_id, "Mã phiếu")
    ly = str(ly_do or "").strip()
    if not ly or len(ly) > 1000:
        raise ValidationError("Ghi lý do sửa số đếm (từ 1 đến 1000 ký tự).")
    async with pool.acquire() as conn, conn.transaction():
        p = await conn.fetchrow(
            "SELECT * FROM public.kiem_ke_ca WHERE id=$1::uuid AND clinic_id=$2::uuid"
            " AND location_id=$3::uuid FOR UPDATE",
            pid,
            identity.clinic_id,
            _co_so(identity),
        )
        if p is None:
            raise NotFoundError("Không tìm thấy phiếu kiểm kê này.")
        if p["trang_thai"] != "CHOT":
            raise ConflictError("Phiếu chưa chốt — sửa trực tiếp số đếm rồi lưu.")
        moi = await conn.fetchval(
            "SELECT id::text FROM public.kiem_ke_ca WHERE phieu_truoc_id=$1::uuid", pid
        )
        if moi:
            return await _doc_phieu(conn, identity, moi)
        cach = await cach_sua(conn, identity, p)
        if cach == "PHAI_HOAN_TAC":
            raise ConflictError("Hoàn tác điều chỉnh tồn trước khi sửa số đếm.")
        chi_ghi_so = cach == "CHI_GHI_SO"
        moi = await conn.fetchval(
            "INSERT INTO public.kiem_ke_ca (clinic_id, location_id, ngay, ca, loai,"
            " tao_boi, phieu_truoc_id, phien_ban, ly_do_sua, chi_ghi_so) VALUES"
            " ($1::uuid, $2::uuid, $3, $4, $5, $6::uuid, $7::uuid, $8, $9, $10)"
            " RETURNING id::text",
            identity.clinic_id,
            _co_so(identity),
            p["ngay"],
            p["ca"],
            p["loai"],
            identity.staff_id,
            pid,
            p["phien_ban"] + 1,
            ly,
            chi_ghi_so,
        )
        await conn.execute(
            "INSERT INTO public.kiem_ke_ca_dong (clinic_id, kiem_ke_ca_id,"
            " drug_catalog_id, don_vi, dem, dem_luc, ly_do) SELECT clinic_id,"
            " $2::uuid, drug_catalog_id, don_vi, dem, dem_luc, ly_do"
            " FROM public.kiem_ke_ca_dong WHERE kiem_ke_ca_id=$1::uuid",
            pid,
            moi,
        )
        await chep_lo_ban_sua(conn, pid, moi)
        await ghi_nhat_ky(
            conn,
            identity=identity,
            event_type="pharmacy.kiem_ke_ca_sua_so_dem",
            aggregate_type="kiem_ke_ca",
            aggregate_id=moi,
            payload={
                "phieu_truoc_id": pid,
                "phien_ban": p["phien_ban"] + 1,
                "ly_do": ly,
                "chi_ghi_so": chi_ghi_so,
            },
        )
        return await _doc_phieu(conn, identity, moi)
