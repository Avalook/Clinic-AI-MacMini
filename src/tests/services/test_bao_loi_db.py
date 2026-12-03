"""Phiếu báo lỗi của nhân viên (03/12/2026), Postgres thật.

Gửi phiếu → gắn ảnh/video → quản lý xem, đổi trạng thái, hoàn tác. Người khác
không gắn tệp vào phiếu của mình được; phiếu cũ quá hạn không nhận thêm tệp.
Trần 20 tệp một phiếu ép ở Postgres — hai lượt tải chen nhau ở tệp thứ 20 chỉ
một lượt thắng, lượt thua nhận 409 câu tiếng Việt.
"""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from pathlib import Path
from typing import Any

import asyncpg
import pytest

from clinicai.api.exceptions import ConflictError, NotFoundError, ValidationError
from clinicai.api.identity import StaffIdentity
from clinicai.services import media_service
from clinicai.services.bao_loi_service import BaoLoiService
from clinicai.services.nhan_tep_luong import TepDaNhan
from tests.services.test_luot_kham_service_db import CLINIC, _nguoi, pool

__all__ = ["pool"]  # fixture dùng lại, không nạp cả module qua pytest_plugins
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6300010000000500010d0a2db40000"
    "000049454e44ae426082"
)
MP4 = b"\x00\x00\x00\x20ftypisom" + b"\x00" * 64


async def _hai_nguoi(pool: asyncpg.Pool) -> tuple[StaffIdentity, StaffIdentity]:
    async with pool.acquire() as conn:
        loc = await conn.fetchval(
            "SELECT id::text FROM clinic_location WHERE clinic_id = $1::uuid"
            " ORDER BY code LIMIT 1",
            CLINIC,
        )
        return await _nguoi(conn, loc, "CASHIER"), await _nguoi(conn, loc, "MANAGEMENT")


@pytest.fixture
def vps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    goc = tmp_path / "vps"
    (goc / ".tam").mkdir(parents=True)
    monkeypatch.setattr(media_service, "MEDIA_LOCAL_ROOT", goc)
    monkeypatch.setattr(media_service, "MEDIA_ROOT", tmp_path / "cfs")
    return goc


def _tep(vps: Path, data: bytes, ten: str | None = "loi.png") -> TepDaNhan:
    tam = vps / ".tam" / f"{uuid.uuid4().hex}.part"
    tam.write_bytes(data)
    return TepDaNhan(
        duong=tam,
        so_byte=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        dau=data[:8192],
        ten=ten,
    )


def _du_lieu(**kw: object) -> dict[str, object]:
    return {
        "ho_ten": "  Chị Lan quầy thuốc ",
        "vai_tro": "Thu ngân",
        "dang_lam": "Lấy thêm thuốc từ kho để bán cho khách",
        "kho_o_buoc": "Phải tạo phiếu chuyển kho trước khi bán",
        "anh_huong": "Khách chờ lâu",
        "muc_do": "mat_thoi_gian",
        "man_hinh": "/thu-ngan/thuoc",
        "so_tep_chon": 2,
        **kw,
    }


async def test_gui_gan_tep_xem_va_doc_lai_dung_byte(
    pool: asyncpg.Pool, vps: Path
) -> None:
    nv, ql = await _hai_nguoi(pool)
    svc = BaoLoiService(pool)
    pid = (await svc.gui(identity=nv, du_lieu=_du_lieu()))["id"]
    anh = await svc.them_tep(identity=nv, phieu_id=pid, tep=_tep(vps, PNG))
    video = await svc.them_tep(
        identity=nv, phieu_id=pid, tep=_tep(vps, MP4, "C:\\x\\quay man.mp4")
    )
    assert (anh["loai"], video["loai"]) == ("ANH", "VIDEO")
    # Tệp đã rời .tam, nằm dưới thư mục của phòng khám.
    assert list((vps / ".tam").iterdir()) == []
    assert (vps / CLINIC / "bao-loi" / pid).is_dir()

    p = next(x for x in await svc.phieu_theo_trang_thai(identity=ql) if x["id"] == pid)
    assert p["ho_ten"] == "Chị Lan quầy thuốc"  # chữ người gửi, đã bỏ khoảng trắng
    assert p["tai_khoan"] == nv.full_name  # người gửi THẬT, từ phiên đăng nhập
    assert p["trang_thai"] == "moi" and p["thieu_tep"] == 0
    assert [t["ten_goc"] for t in p["tep"]] == ["loi.png", "quay man.mp4"]

    mo = await svc.mo_tep(identity=ql, tep_id=video["id"])
    try:
        assert mo.f.read() == MP4 and mo.mime == "video/mp4"
    finally:
        mo.f.close()


async def test_ten_vai_bo_trong_thi_lay_theo_tai_khoan(pool: asyncpg.Pool) -> None:
    nv, ql = await _hai_nguoi(pool)
    svc = BaoLoiService(pool)
    pid = (await svc.gui(identity=nv, du_lieu=_du_lieu(ho_ten="  ", vai_tro=None)))[
        "id"
    ]
    p = next(x for x in await svc.phieu_theo_trang_thai(identity=ql) if x["id"] == pid)
    assert p["ho_ten"] == nv.full_name and p["vai_tro"] == "CASHIER"


@pytest.mark.parametrize(
    ("sua", "cau"),
    [
        ({"kho_o_buoc": "   "}, "Khó khăn ở bước nào"),
        ({"muc_do": "rat_nang"}, "mức độ"),
        ({"muc_do": None}, "mức độ"),
        ({"so_tep_chon": 21}, "20"),
        ({"so_tep_chon": -1}, "20"),
        ({"so_tep_chon": "3"}, "20"),
        ({"dang_lam": "x" * 4001}, "Bạn đang làm gì"),
    ],
)
async def test_du_lieu_rac_bi_tu_choi_khong_ghi_gi(
    pool: asyncpg.Pool, sua: dict[str, object], cau: str
) -> None:
    nv, _ = await _hai_nguoi(pool)
    with pytest.raises(ValidationError, match=cau):
        await BaoLoiService(pool).gui(identity=nv, du_lieu=_du_lieu(**sua))
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM phieu_bao_loi WHERE gui_boi_staff_id = $1::uuid",
            nv.staff_id,
        )
        == 0
    )


async def test_nguoi_khac_va_phieu_qua_han_khong_gan_tep_duoc(
    pool: asyncpg.Pool, vps: Path
) -> None:
    nv, ql = await _hai_nguoi(pool)
    svc = BaoLoiService(pool)
    pid = (await svc.gui(identity=nv, du_lieu=_du_lieu()))["id"]
    with pytest.raises(NotFoundError):
        await svc.kiem_cua_minh(identity=ql, phieu_id=pid)
    with pytest.raises(NotFoundError):
        await svc.them_tep(identity=ql, phieu_id=pid, tep=_tep(vps, PNG))
    await pool.execute(
        "UPDATE phieu_bao_loi SET gui_luc = now() - interval '61 minutes'"
        " WHERE id = $1::uuid",
        pid,
    )
    with pytest.raises(NotFoundError):
        await svc.them_tep(identity=nv, phieu_id=pid, tep=_tep(vps, PNG))
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM phieu_bao_loi_tep WHERE phieu_id = $1::uuid", pid
        )
        == 0
    )


async def test_khong_phai_anh_video_bi_tu_choi(pool: asyncpg.Pool, vps: Path) -> None:
    nv, _ = await _hai_nguoi(pool)
    svc = BaoLoiService(pool)
    pid = (await svc.gui(identity=nv, du_lieu=_du_lieu()))["id"]
    with pytest.raises(ValidationError):
        await svc.them_tep(identity=nv, phieu_id=pid, tep=_tep(vps, b"%PDF-1.7" * 9))


async def _chen_tep(conn: asyncpg.Connection, pid: str, nv: StaffIdentity) -> None:
    await conn.execute(
        "INSERT INTO phieu_bao_loi_tep (clinic_id, phieu_id, khoa, mime, loai,"
        " so_byte, sha256, tai_len_boi_staff_id)"
        " VALUES ($1::uuid, $2::uuid, $3, 'image/png', 'ANH', 1, 'x', $4::uuid)",
        CLINIC,
        pid,
        f"test/{uuid.uuid4().hex}",
        nv.staff_id,
    )


async def test_tep_thu_21_bi_tu_choi_409(pool: asyncpg.Pool, vps: Path) -> None:
    nv, _ = await _hai_nguoi(pool)
    svc = BaoLoiService(pool)
    pid = (await svc.gui(identity=nv, du_lieu=_du_lieu(so_tep_chon=20)))["id"]
    async with pool.acquire() as conn:
        for _ in range(20):
            await _chen_tep(conn, pid, nv)
    with pytest.raises(ConflictError, match="đủ 20 tệp"):
        await svc.them_tep(identity=nv, phieu_id=pid, tep=_tep(vps, PNG))
    # Tệp hỏng không bị bỏ lại trên ổ.
    assert not any((vps / CLINIC / "bao-loi").rglob("*.png"))


async def test_hai_luot_tai_chen_nhau_o_tep_thu_20_chi_mot_thang(
    pool: asyncpg.Pool,
) -> None:
    """Bất biến ép ở Postgres (trigger khoá dòng phiếu rồi mới đếm): giao dịch 1
    thêm tệp thứ 20 CHƯA commit; giao dịch 2 thêm cùng lúc phải chờ, rồi thua."""
    nv, _ = await _hai_nguoi(pool)
    pid = (await BaoLoiService(pool).gui(identity=nv, du_lieu=_du_lieu()))["id"]
    async with pool.acquire() as conn:
        for _ in range(19):
            await _chen_tep(conn, pid, nv)
    c1 = await pool.acquire()
    c2 = await pool.acquire()
    try:
        tx1 = c1.transaction()
        await tx1.start()
        await _chen_tep(c1, pid, nv)
        luot2 = asyncio.create_task(_chen_tep(c2, pid, nv))
        # Lượt 2 phải đang CHỜ khoá dòng phiếu (không kiểm bằng giờ — hỏi Postgres).
        for _ in range(200):
            cho = await pool.fetchval(
                "SELECT count(*) FROM pg_stat_activity"
                " WHERE wait_event_type = 'Lock' AND query LIKE '%phieu_bao_loi_tep%'"
            )
            if cho:
                break
            await asyncio.sleep(0)
        assert not luot2.done()
        await tx1.commit()
        with pytest.raises(asyncpg.CheckViolationError):
            await luot2
    finally:
        await pool.release(c1)
        await pool.release(c2)
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM phieu_bao_loi_tep WHERE phieu_id = $1::uuid", pid
        )
        == 20
    )


async def test_doi_trang_thai_va_hoan_tac_chi_them_dong(pool: asyncpg.Pool) -> None:
    nv, ql = await _hai_nguoi(pool)
    svc = BaoLoiService(pool)
    pid = (await svc.gui(identity=nv, du_lieu=_du_lieu()))["id"]

    async def tt() -> dict[str, Any]:
        return next(
            x for x in await svc.phieu_theo_trang_thai(identity=ql) if x["id"] == pid
        )

    # Cùng trạng thái, không ghi chú → không ghi dòng thừa.
    assert (
        await svc.ghi_xu_ly(identity=ql, phieu_id=pid, trang_thai="moi", ghi_chu="  ")
    )["doi"] is False
    await svc.ghi_xu_ly(
        identity=ql, phieu_id=pid, trang_thai="da_sua", ghi_chu="Đã sửa ở PR #690"
    )
    p = await tt()
    assert p["trang_thai"] == "da_sua" and p["trang_thai_truoc"] == "moi"
    assert p["lich_su"][0]["ghi_chu"] == "Đã sửa ở PR #690"
    assert pid not in [
        x["id"] for x in await svc.phieu_theo_trang_thai(identity=ql, trang_thai="moi")
    ]
    # Hoàn tác = thêm dòng trả về trạng thái trước; dòng cũ còn nguyên.
    await svc.ghi_xu_ly(
        identity=ql, phieu_id=pid, trang_thai=str(p["trang_thai_truoc"]), ghi_chu=None
    )
    p = await tt()
    assert p["trang_thai"] == "moi" and len(p["lich_su"]) == 2
    with pytest.raises(ValidationError):
        await svc.ghi_xu_ly(identity=ql, phieu_id=pid, trang_thai="xoa", ghi_chu=None)
    with pytest.raises(NotFoundError):
        await svc.ghi_xu_ly(
            identity=ql, phieu_id=str(uuid.uuid4()), trang_thai="da_sua", ghi_chu=None
        )


async def test_service_role_khoa_dong_duoc_nhung_khong_sua_duoc_phieu(
    pool: asyncpg.Pool,
) -> None:
    """API có thể nối DB bằng service_role (không phải owner). Khoá dòng phiếu
    (trigger trần 20 tệp + đổi trạng thái) cần quyền UPDATE ít nhất một cột —
    thiếu thì prod "permission denied" mà test chạy bằng owner không thấy.
    Quyền cấp đúng cột `id`: khoá được, sửa nội dung phiếu thì không."""
    nv, _ql = await _hai_nguoi(pool)
    pid = (await BaoLoiService(pool).gui(identity=nv, du_lieu=_du_lieu()))["id"]
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("SET LOCAL ROLE service_role")
            await conn.execute(
                "SELECT 1 FROM public.phieu_bao_loi WHERE id = $1::uuid FOR UPDATE",
                pid,
            )
            # Trigger trần 20 tệp khoá dòng phiếu với quyền người gọi.
            await conn.execute(
                "INSERT INTO public.phieu_bao_loi_tep (clinic_id, phieu_id, khoa,"
                " mime, loai, so_byte, sha256, tai_len_boi_staff_id)"
                " VALUES ($1::uuid, $2::uuid, $3, 'image/png', 'ANH', 1, $4, $5::uuid)",
                nv.clinic_id,
                pid,
                f"thu/{uuid.uuid4().hex}.png",
                "0" * 64,
                nv.staff_id,
            )
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                async with conn.transaction():
                    await conn.execute(
                        "UPDATE public.phieu_bao_loi SET kho_o_buoc = 'sửa' "
                        "WHERE id = $1::uuid",
                        pid,
                    )
            # Thoát vai trước khi giao dịch đóng (giao dịch vẫn commit tệp thử —
            # DB tạm của test-nhanh, xoá sau lượt chạy).
            await conn.execute("RESET ROLE")
