"""PHIẾU BÁO LỖI CỦA NHÂN VIÊN (Tuyền 03/12/2026) — phần đọc/ghi. Luật thuần ở
``bao_loi_luat.py``.

Nút nổi ở mọi màn → nhân viên gửi phiếu (3 câu + mức độ) → tải từng ảnh/video
→ quản lý xem ở Vận hành hệ thống, đánh dấu đang sửa / đã sửa / bỏ qua.

Tệp đi CÙNG ĐƯỜNG với ảnh chuyển khoản (không làm đường thứ hai): thân request
chảy thẳng vào ổ VPS (``nhan_tep_luong``, kiểu kiểm bằng byte đầu ngay khi
nhận), đổi tên về chỗ ở thật, container day-tep đẩy sang Viettel CFS sau.

Ai gửi: mọi nhân viên đăng nhập. Họ tên + vai trên phiếu là chữ người gửi để lại
(điền sẵn theo tài khoản, sửa được); người gửi THẬT là ``gui_boi_staff_id``.
Ai xem / xử lý: quyền ``ops.view`` (router gác).
"""

from __future__ import annotations

import os
import uuid
from typing import Any

import asyncpg
import structlog

from clinicai.api.exceptions import ConflictError, NotFoundError, ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.core.kho_tep import KHO_VPS, chay_tren_kho, don_tren_kho
from clinicai.services import media_service
from clinicai.services.bao_loi_luat import (
    MUC_DO,
    TOI_DA_TEP,
    TRANG_THAI,
    chuan_chu,
    ghep_phieu,
    kieu_tep,
    ten_goc,
)
from clinicai.services.nhan_tep_luong import TepDaNhan
from clinicai.services.tep_ket_qua_service import TepMoDoc

logger = structlog.get_logger()

#: Người gửi chỉ được thêm tệp vào phiếu của chính mình trong khoảng này —
#: đủ cho video lớn qua mạng chậm, không để phiếu cũ bị nhét thêm tệp về sau.
HAN_THEM_TEP_PHUT = 60


class BaoLoiService:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def gui(
        self, *, identity: StaffIdentity, du_lieu: dict[str, Any]
    ) -> dict[str, Any]:
        """Tạo phiếu. Tệp tải sau, từng tệp một (``them_tep``)."""
        muc_do = du_lieu.get("muc_do")
        if muc_do not in MUC_DO:
            raise ValidationError("Chọn mức độ ảnh hưởng.")
        so_tep = du_lieu.get("so_tep_chon") or 0
        if not isinstance(so_tep, int) or not 0 <= so_tep <= TOI_DA_TEP:
            raise ValidationError(f"Tối đa {TOI_DA_TEP} tệp một phiếu.")
        phieu_id = await self._pool.fetchval(
            """
            INSERT INTO public.phieu_bao_loi
                (clinic_id, gui_boi_staff_id, ho_ten, vai_tro, dang_lam, kho_o_buoc,
                 anh_huong, muc_do, man_hinh, trinh_duyet, co_man, so_tep_chon)
            VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
            RETURNING id::text
            """,
            identity.clinic_id,
            identity.staff_id,
            chuan_chu(du_lieu.get("ho_ten"), "ho_ten") or identity.full_name,
            chuan_chu(du_lieu.get("vai_tro"), "vai_tro") or identity.role.value,
            chuan_chu(du_lieu.get("dang_lam"), "dang_lam"),
            chuan_chu(du_lieu.get("kho_o_buoc"), "kho_o_buoc", bat_buoc=True),
            chuan_chu(du_lieu.get("anh_huong"), "anh_huong"),
            muc_do,
            chuan_chu(du_lieu.get("man_hinh"), "man_hinh"),
            chuan_chu(du_lieu.get("trinh_duyet"), "trinh_duyet"),
            chuan_chu(du_lieu.get("co_man"), "co_man"),
            so_tep,
        )
        logger.info(
            "phieu_bao_loi_gui", phieu_id=phieu_id, muc_do=muc_do, so_tep=so_tep
        )
        return {"id": phieu_id}

    async def kiem_cua_minh(self, *, identity: StaffIdentity, phieu_id: str) -> None:
        """Phiếu của chính người gọi, gửi trong ``HAN_THEM_TEP_PHUT`` phút qua. Gọi
        TRƯỚC khi nhận byte nào của tệp, và lại lần nữa trước khi cất."""
        cua_minh = await self._pool.fetchval(
            """
            SELECT 1 FROM public.phieu_bao_loi
             WHERE clinic_id = $1::uuid AND id = $2::uuid
               AND gui_boi_staff_id = $3::uuid
               AND gui_luc > now() - make_interval(mins => $4)
            """,
            identity.clinic_id,
            phieu_id,
            identity.staff_id,
            HAN_THEM_TEP_PHUT,
        )
        if cua_minh is None:
            raise NotFoundError(
                "Không tìm thấy phiếu báo lỗi để gắn tệp — hãy gửi phiếu mới."
            )

    async def them_tep(
        self, *, identity: StaffIdentity, phieu_id: str, tep: TepDaNhan
    ) -> dict[str, Any]:
        """Cất một tệp (đã nằm ở ``.tam`` của ổ VPS) vào phiếu của CHÍNH người gửi."""
        mime, ext, loai = kieu_tep(tep)
        await self.kiem_cua_minh(identity=identity, phieu_id=phieu_id)
        khoa = f"{identity.clinic_id}/bao-loi/{phieu_id}/{uuid.uuid4().hex}{ext}"
        path = media_service.goc_vps() / khoa
        nguon = tep.duong

        def _dat() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            os.replace(nguon, path)
            path.chmod(0o600)

        await chay_tren_kho(_dat, kho=KHO_VPS)
        try:
            tep_id = await self._pool.fetchval(
                """
                INSERT INTO public.phieu_bao_loi_tep
                    (clinic_id, phieu_id, khoa, mime, loai, ten_goc, so_byte, sha256,
                     tai_len_boi_staff_id)
                VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6, $7, $8, $9::uuid)
                RETURNING id::text
                """,
                identity.clinic_id,
                phieu_id,
                khoa,
                mime,
                loai,
                ten_goc(tep.ten),
                tep.so_byte,
                tep.sha256,
                identity.staff_id,
            )
        except BaseException as loi:
            await don_tren_kho(
                lambda: path.unlink(missing_ok=True),
                viec=f"xoa_tep_bao_loi_hong:{path}",
                kho=KHO_VPS,
            )
            if (
                isinstance(loi, asyncpg.CheckViolationError)
                and getattr(loi, "constraint_name", None)
                == "phieu_bao_loi_tep_toi_da_20"
            ):
                raise ConflictError(f"Phiếu đã đủ {TOI_DA_TEP} tệp.") from loi
            raise
        logger.info(
            "phieu_bao_loi_them_tep", phieu_id=phieu_id, loai=loai, bytes=tep.so_byte
        )
        return {"id": tep_id, "loai": loai}

    async def phieu_theo_trang_thai(
        self,
        *,
        identity: StaffIdentity,
        trang_thai: str | None = None,
        gioi_han: int = 200,
    ) -> list[dict[str, Any]]:
        """Phiếu mới gửi trước, kèm tệp + sổ xử lý. ``trang_thai`` lọc theo trạng thái
        TÍNH RA (không lưu)."""
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT p.id::text AS id, p.gui_luc, p.ho_ten, p.vai_tro, p.dang_lam,
                       p.kho_o_buoc, p.anh_huong, p.muc_do, p.man_hinh, p.trinh_duyet,
                       p.co_man, p.so_tep_chon, s.full_name AS tai_khoan
                  FROM public.phieu_bao_loi p
                  LEFT JOIN public.staff s ON s.id = p.gui_boi_staff_id
                 WHERE p.clinic_id = $1::uuid
                 ORDER BY p.gui_luc DESC, p.id
                 LIMIT $2
                """,
                identity.clinic_id,
                gioi_han,
            )
            ids = [r["id"] for r in rows]
            teps = await conn.fetch(
                """
                SELECT id::text AS id, phieu_id::text AS phieu_id, loai, mime, ten_goc,
                       so_byte
                  FROM public.phieu_bao_loi_tep
                 WHERE clinic_id = $1::uuid AND phieu_id = ANY($2::uuid[])
                 ORDER BY tai_len_luc, id
                """,
                identity.clinic_id,
                ids,
            )
            xu_ly = await conn.fetch(
                """
                SELECT x.phieu_id::text AS phieu_id, x.trang_thai, x.ghi_chu, x.luc,
                       s.full_name AS boi
                  FROM public.phieu_bao_loi_xu_ly x
                  LEFT JOIN public.staff s ON s.id = x.boi_staff_id
                 WHERE x.clinic_id = $1::uuid AND x.phieu_id = ANY($2::uuid[])
                 ORDER BY x.luc DESC, x.id DESC
                """,
                identity.clinic_id,
                ids,
            )
        return ghep_phieu(
            [dict(r) for r in rows],
            [dict(t) for t in teps],
            [dict(x) for x in xu_ly],
            trang_thai,
        )

    async def ghi_xu_ly(
        self, *, identity: StaffIdentity, phieu_id: str, trang_thai: str, ghi_chu: Any
    ) -> dict[str, Any]:
        """Thêm một dòng sổ xử lý. Không đổi gì (cùng trạng thái, không ghi chú) →
        không ghi dòng thừa."""
        if trang_thai not in TRANG_THAI:
            raise ValidationError("Trạng thái không hợp lệ.")
        chu = chuan_chu(ghi_chu, "ghi_chu")
        async with self._pool.acquire() as conn, conn.transaction():
            co = await conn.fetchval(
                "SELECT 1 FROM public.phieu_bao_loi"
                " WHERE clinic_id = $1::uuid AND id = $2::uuid FOR UPDATE",
                identity.clinic_id,
                phieu_id,
            )
            if co is None:
                raise NotFoundError("Không tìm thấy phiếu báo lỗi này.")
            hien = await conn.fetchval(
                "SELECT trang_thai FROM public.phieu_bao_loi_xu_ly"
                " WHERE clinic_id = $1::uuid AND phieu_id = $2::uuid"
                " ORDER BY luc DESC, id DESC LIMIT 1",
                identity.clinic_id,
                phieu_id,
            )
            if (hien or "moi") == trang_thai and chu is None:
                return {"id": phieu_id, "trang_thai": trang_thai, "doi": False}
            await conn.execute(
                """
                INSERT INTO public.phieu_bao_loi_xu_ly
                    (clinic_id, phieu_id, trang_thai, ghi_chu, boi_staff_id)
                VALUES ($1::uuid, $2::uuid, $3, $4, $5::uuid)
                """,
                identity.clinic_id,
                phieu_id,
                trang_thai,
                chu,
                identity.staff_id,
            )
        return {"id": phieu_id, "trang_thai": trang_thai, "doi": True}

    async def mo_tep(self, *, identity: StaffIdentity, tep_id: str) -> TepMoDoc:
        """Mở sẵn một tệp của phòng khám này (ổ VPS trước, CFS sau). Người gọi
        đọc bằng ``doc_dan`` (tự đóng tệp)."""
        from clinicai.services.tep_ket_qua_service import _tim_ban

        r = await self._pool.fetchrow(
            "SELECT khoa, vi_tri, mime, so_byte FROM public.phieu_bao_loi_tep"
            " WHERE clinic_id = $1::uuid AND id = $2::uuid",
            identity.clinic_id,
            tep_id,
        )
        if r is None:
            raise NotFoundError("Không tìm thấy tệp này.")
        duong, kho, f = await _tim_ban(str(r["khoa"]), str(r["vi_tri"]), mo=True)
        assert f is not None
        return TepMoDoc(
            f=f,
            kho=kho,
            duong=duong,
            mime=str(r["mime"]),
            so_byte=int(r["so_byte"]),
            ten="",
        )


__all__ = ["HAN_THEM_TEP_PHUT", "BaoLoiService"]
