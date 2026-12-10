"""Vòng đẩy phiếu báo lỗi ra Notion / Telegram (09/12/2026), Postgres thật.

Notion / Telegram được thay bằng hàm ghi lại lượt gọi — test không gọi mạng.
"""

from __future__ import annotations

from typing import Any

import asyncpg
import pytest

from clinicai.services import bao_loi_day_ra
from clinicai.services.bao_loi_day_ra import CauHinh, GuiRaError, day_ra_mot_vong
from clinicai.services.bao_loi_service import BaoLoiService
from tests.services.test_bao_loi_db import _du_lieu, _hai_nguoi, pool

__all__ = ["pool"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

CH = CauHinh(
    notion_key="k",
    notion_nguon="ds",
    tg_token="t",
    tg_chat="-1003672911684",
    tg_topic=5657,
    link_goc="https://dr4women.io.vn",
)


def _ma(props: dict[str, Any]) -> str:
    return str(props["Mã phiếu"]["rich_text"][0]["text"]["content"])


class Gia:
    """Notion + Telegram giả. ``hong[kenh] = mã HTTP`` → kênh đó trả lỗi;
    ``hong_phieu = {id}`` → chỉ phiếu đó bị Notion từ chối (400)."""

    def __init__(self, mp: pytest.MonkeyPatch) -> None:
        self.tin: list[str] = []
        self.tao: dict[str, str] = {}  # mã phiếu → id trang đã TẠO trên Notion
        self.ghi: list[tuple[str | None, dict[str, Any]]] = []
        self.hong: dict[str, int] = {}
        self.hong_phieu: set[str] = set()
        #: id trang người dùng đã xoá trên Notion → mã Notion trả khi sửa nó
        #: (400 = còn trong thùng rác, 404 = đã xoá hẳn).
        self.xoa: dict[str, int] = {}
        mp.setattr(bao_loi_day_ra, "gui_telegram", self._tg)
        mp.setattr(bao_loi_day_ra, "ghi_notion", self._notion)
        mp.setattr(bao_loi_day_ra, "tim_trang_notion", self._tim)
        mp.setattr(bao_loi_day_ra, "trang_notion_da_xoa", self._da_xoa)
        mp.setattr(bao_loi_day_ra, "LO_MOI_VONG", 1000)

    async def _da_xoa(self, _c: object, _ch: CauHinh, page_id: str) -> bool:
        return page_id in self.xoa

    async def _tg(self, _c: object, ch: CauHinh, chu: str) -> None:
        assert ch.tg_topic == 5657
        if "telegram" in self.hong:
            raise GuiRaError("telegram", self.hong["telegram"], "chat not found")
        self.tin.append(chu)

    async def _tim(self, _c: object, _ch: CauHinh, phieu_id: str) -> str | None:
        return self.tao.get(phieu_id)

    async def _notion(
        self, _c: object, _ch: CauHinh, page_id: str | None, props: dict[str, Any]
    ) -> str:
        if "notion" in self.hong:
            raise GuiRaError("notion", self.hong["notion"], "object_not_found")
        if _ma(props) in self.hong_phieu:
            raise GuiRaError("notion", 400, "validation_error")
        if page_id in self.xoa:
            raise GuiRaError("notion", self.xoa[page_id], "archived / not found")
        self.ghi.append((page_id, props))
        if page_id is None:
            page_id = self.tao[_ma(props)] = f"trang-{len(self.tao) + 1}"
        return page_id

    def cua(self, phieu_id: str) -> list[tuple[str | None, dict[str, Any]]]:
        return [g for g in self.ghi if _ma(g[1]) == phieu_id]

    def tin_cua(self, phieu_id: str) -> list[str]:
        return [t for t in self.tin if phieu_id in t]


async def _so(pool: asyncpg.Pool, phieu_id: str) -> asyncpg.Record | None:
    return await pool.fetchrow(
        "SELECT * FROM phieu_bao_loi_day_ra WHERE phieu_id = $1::uuid", phieu_id
    )


async def _phieu(pool: asyncpg.Pool) -> str:
    nv, _ = await _hai_nguoi(pool)
    return str((await BaoLoiService(pool).gui(identity=nv, du_lieu=_du_lieu()))["id"])


async def test_phieu_moi_bao_mot_lan_va_cap_nhat_khi_doi_trang_thai(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = Gia(monkeypatch)
    nv, ql = await _hai_nguoi(pool)
    svc = BaoLoiService(pool)
    pid = (await svc.gui(identity=nv, du_lieu=_du_lieu()))["id"]

    await day_ra_mot_vong(pool, CH)
    assert len(gia.tin_cua(pid)) == 1
    tao = gia.cua(pid)
    assert len(tao) == 1 and tao[0][0] is None, "lần đầu: TẠO trang"
    assert tao[0][1]["Trạng thái xử lý"] == {"select": {"name": "Chưa sửa"}}
    so = await _so(pool, pid)
    assert so is not None and so["telegram_luc"] is not None
    trang = so["notion_page_id"]
    assert trang

    await day_ra_mot_vong(pool, CH)
    assert len(gia.tin_cua(pid)) == 1 and len(gia.cua(pid)) == 1, "không đổi → im"

    await svc.ghi_xu_ly(identity=ql, phieu_id=pid, trang_thai="da_sua", ghi_chu="xong")
    await day_ra_mot_vong(pool, CH)
    sau = gia.cua(pid)
    assert len(sau) == 2 and sau[1][0] == trang, "đổi trạng thái → SỬA đúng trang cũ"
    assert sau[1][1]["Trạng thái xử lý"] == {"select": {"name": "Đã sửa"}}
    assert "Xử lý xong lúc" not in sau[1][1], "Tuyền xoá cột này trên Notion 10/12"
    assert len(gia.tin_cua(pid)) == 1, "đổi trạng thái không báo Telegram lại"


async def test_phieu_moi_nhan_so_ke_tiep_va_tieu_de_theo_so(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Số thứ tự do Postgres cấp lúc gửi (sequence), tăng dần, không trùng; tiêu
    đề Notion = "Báo lỗi số NNN ngày dd/mm/yy lúc HH:MM" (Tuyền 10/12)."""
    gia = Gia(monkeypatch)
    a = await _phieu(pool)
    b = await _phieu(pool)
    so = dict(
        await pool.fetch(
            "SELECT id::text, so FROM phieu_bao_loi WHERE id = ANY($1::uuid[])", [a, b]
        )
    )
    assert so[b] == so[a] + 1, "phiếu sau lấy số kế tiếp"
    await day_ra_mot_vong(pool, CH)
    ten = gia.cua(b)[0][1]["Name"]["title"][0]["text"]["content"]
    assert ten.startswith(f"Báo lỗi số {so[b]:03d} ngày ")
    with pytest.raises(asyncpg.UniqueViolationError):
        await pool.execute(
            "UPDATE phieu_bao_loi SET so = $1 WHERE id = $2::uuid", so[a], b
        )


async def test_trang_ghi_bang_khuon_cot_cu_duoc_ghi_lai_mot_lan(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Đổi khuôn cột Notion (09/12: tên cột theo form, giờ VN) ⇒ trang đã ghi
    bằng khuôn cũ phải được SỬA lại một lần, không tạo trang mới."""
    gia = Gia(monkeypatch)
    pid = await _phieu(pool)
    await day_ra_mot_vong(pool, CH)
    trang = gia.cua(pid)[0]
    await pool.execute(  # đúng dấu prod đang lưu trước khi có số khuôn ("moi|2")
        "UPDATE phieu_bao_loi_day_ra"
        " SET notion_dau = regexp_replace(notion_dau, '^k[0-9]+[|]', '')"
        " WHERE phieu_id = $1::uuid",
        pid,
    )
    so = await _so(pool, pid)
    assert so is not None and not so["notion_dau"].startswith("k")
    await day_ra_mot_vong(pool, CH)
    await day_ra_mot_vong(pool, CH)
    lan = gia.cua(pid)
    assert len(lan) == 2 and lan[1][0] == "trang-1", "sửa đúng trang cũ, đúng một lần"
    assert trang[0] is None and len(gia.tin_cua(pid)) == 1, "không báo Telegram lại"


@pytest.mark.parametrize("ma", [400, 404])
async def test_trang_bi_xoa_tren_notion_thi_bo_qua_khong_chan_phieu_khac(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch, ma: int
) -> None:
    """Tuyền xoá dòng thử trên Notion (09/12). Phiếu đó đổi trạng thái ⇒ KHÔNG
    tạo lại trang, KHÔNG thử mãi, và (404) KHÔNG làm dừng cả kênh — phiếu mới
    hơn vẫn lên Notion trong cùng vòng."""
    gia = Gia(monkeypatch)
    nv, ql = await _hai_nguoi(pool)
    svc = BaoLoiService(pool)
    cu = (await svc.gui(identity=nv, du_lieu=_du_lieu()))["id"]
    await day_ra_mot_vong(pool, CH)
    trang = gia.tao[cu]
    gia.xoa[trang] = ma

    await svc.ghi_xu_ly(identity=ql, phieu_id=cu, trang_thai="bo_qua", ghi_chu="thử")
    moi = (await svc.gui(identity=nv, du_lieu=_du_lieu()))["id"]
    await day_ra_mot_vong(pool, CH)

    so = await _so(pool, cu)
    assert so is not None and so["notion_page_id"] == trang, "giữ trang cũ"
    assert "đã bị xoá" in (so["notion_loi"] or "")
    assert len(gia.cua(moi)) == 1, "phiếu mới vẫn lên Notion — kênh không bị dừng"
    assert cu not in gia.tao or gia.tao[cu] == trang

    await day_ra_mot_vong(pool, CH)
    assert len(gia.cua(cu)) == 1, "vòng sau im — không thử lại trang đã xoá mãi"


async def test_kenh_sap_thi_ghi_loi_tung_kenh_va_vong_sau_day_lai(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = Gia(monkeypatch)
    pid = await _phieu(pool)
    gia.hong = {"notion": 404, "telegram": 0}

    dem = await day_ra_mot_vong(pool, CH)  # không ném
    assert dem["loi"] >= 2
    so = await _so(pool, pid)
    assert (
        so is not None and so["notion_page_id"] is None and so["telegram_luc"] is None
    )
    assert "404" in so["notion_loi"] and "telegram 0" in so["telegram_loi"]

    gia.hong = {"telegram": 503}  # Notion lên lại, Telegram vẫn sập
    await day_ra_mot_vong(pool, CH)
    so = await _so(pool, pid)
    assert so is not None and so["notion_page_id"] and so["notion_loi"] is None
    assert "503" in so["telegram_loi"], "Notion được không xoá lỗi của Telegram"

    gia.hong = {}
    await day_ra_mot_vong(pool, CH)
    so = await _so(pool, pid)
    assert so is not None and so["telegram_loi"] is None
    assert len(gia.tin_cua(pid)) == 1 and len(gia.cua(pid)) == 1


async def test_mot_phieu_bi_tu_choi_khong_chan_phieu_sau(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = Gia(monkeypatch)
    xau, tot = await _phieu(pool), await _phieu(pool)
    gia.hong_phieu = {xau}
    await day_ra_mot_vong(pool, CH)
    so_xau, so_tot = await _so(pool, xau), await _so(pool, tot)
    assert so_xau is not None and "400" in so_xau["notion_loi"]
    assert so_tot is not None and so_tot["notion_page_id"], "phiếu sau vẫn lên"


async def test_tao_xong_ma_chua_ghi_so_thi_khong_tao_trang_thu_hai(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Notion đã tạo trang nhưng ghi sổ hỏng (DB rớt / tiến trình chết) → vòng
    sau tìm lại trang theo Mã phiếu và SỬA nó, không tạo trang mồ côi."""
    gia = Gia(monkeypatch)
    pid = await _phieu(pool)
    that = bao_loi_day_ra._ghi_so_day

    async def hong_khi_ghi_notion(p: Any, phieu: Any, **cot: Any) -> None:
        if "notion_page_id" in cot and phieu["id"] == pid:
            raise asyncpg.PostgresError("rớt kết nối")
        await that(p, phieu, **cot)

    monkeypatch.setattr(bao_loi_day_ra, "_ghi_so_day", hong_khi_ghi_notion)
    await day_ra_mot_vong(pool, CH)  # không ném
    assert pid in gia.tao, "trang đã tạo trên Notion"
    so = await _so(pool, pid)
    assert so is None or so["notion_page_id"] is None, "nhưng sổ chưa ghi"
    monkeypatch.setattr(bao_loi_day_ra, "_ghi_so_day", that)

    await day_ra_mot_vong(pool, CH)
    ghi = gia.cua(pid)
    assert [g[0] for g in ghi] == [None, gia.tao[pid]], "lần 2 SỬA trang đã có"
    so = await _so(pool, pid)
    assert so is not None and so["notion_page_id"] == gia.tao[pid]


async def test_tien_trinh_khac_dang_day_thi_bo_qua(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = Gia(monkeypatch)
    pid = await _phieu(pool)
    async with pool.acquire() as khac:
        await khac.execute("SELECT pg_advisory_lock($1)", bao_loi_day_ra._KHOA)
        try:
            dem = await day_ra_mot_vong(pool, CH)
        finally:
            await khac.execute("SELECT pg_advisory_unlock($1)", bao_loi_day_ra._KHOA)
    assert dem == {"telegram": 0, "notion": 0, "loi": 0}
    assert gia.tin_cua(pid) == [] and gia.cua(pid) == []


async def test_chua_cau_hinh_thi_khong_dung_gi(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = Gia(monkeypatch)
    pid = await _phieu(pool)
    tat = CauHinh(None, None, None, None, None, "https://x")
    assert await day_ra_mot_vong(pool, tat) == {"telegram": 0, "notion": 0, "loi": 0}
    assert gia.tin == [] and gia.ghi == []
    assert await _so(pool, pid) is None


async def test_chi_bat_notion_thi_khong_gui_telegram(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    gia = Gia(monkeypatch)
    pid = await _phieu(pool)
    await day_ra_mot_vong(pool, CauHinh("k", "ds", None, None, None, "https://x"))
    assert gia.tin_cua(pid) == [] and len(gia.cua(pid)) == 1
