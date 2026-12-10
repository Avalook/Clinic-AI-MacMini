"""ĐẨY PHIẾU BÁO LỖI RA NOTION + TELEGRAM (Tuyền 09/12/2026).

Hệ thống là GỐC (``phieu_bao_loi`` + sổ xử lý). Notion là bản chép để xem —
một dòng mỗi phiếu ở bảng "Theo dõi báo lỗi từ hệ thống Avalix [Dr4women]",
cột trùng các ô trên màn Báo lỗi nhân viên. Telegram là tiếng chuông vào topic
báo lỗi của nhóm — chỉ phiếu MỚI (phiếu có từ trước migration 20261209300000
đã được đánh dấu đã báo).

Chạy mỗi phút trong worker su-kien, KHÔNG ở lượt nhân viên bấm Gửi: Notion
chậm hay sập thì nhân viên không phải chờ. Sổ ``phieu_bao_loi_day_ra`` giữ đã
đẩy tới đâu; lỗi thì vòng sau thử lại. Một chiều: sửa trên Notion không về hệ.

Ảnh/video lên ô Tệp của trang Notion (Tuyền 09/12 tối) — do
``bao_loi_tep_notion`` chạy trong worker day-tep (container gắn ổ tệp); vòng
này không gửi ô đó. Telegram chỉ báo số tệp + link.

Bật bằng biến môi trường, chỉ đặt ở ``.env.prod`` (staging không đặt ⇒ không
đẩy gì — staging nạp lại bản sao prod mỗi đêm, không được dội lên Notion thật):
  NOTION_API_KEY, BAO_LOI_NOTION_DATA_SOURCE_ID    → chép Notion
  TELEGRAM_BOT_TOKEN, TELEGRAM_BAO_LOI_CHAT_ID,
  TELEGRAM_BAO_LOI_THREAD_ID (topic, tuỳ chọn)      → báo Telegram
  BAO_LOI_LINK_GOC (mặc định https://dr4women.io.vn)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import asyncpg
import httpx
import structlog

from clinicai.core.clock import CLINIC_TZ
from clinicai.services.bao_loi_noi_dung import (
    KHUON_NOTION,
    thuoc_tinh_notion,
    tin_telegram,
)

logger = structlog.get_logger()

NHIP_GIAY = 60
#: Phiếu tối đa mỗi vòng — Notion giới hạn ~3 lượt gọi/giây; đẩy bù phiếu cũ
#: lần đầu thì chia ra nhiều phút, không dội.
LO_MOI_VONG = 20
NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2025-09-03"


@dataclass(frozen=True)
class CauHinh:
    notion_key: str | None
    notion_nguon: str | None
    tg_token: str | None
    tg_chat: str | None
    tg_topic: int | None
    link_goc: str

    @property
    def notion(self) -> bool:
        return bool(self.notion_key and self.notion_nguon)

    @property
    def telegram(self) -> bool:
        return bool(self.tg_token and self.tg_chat)


def cau_hinh_day_ra(env: dict[str, str] | None = None) -> CauHinh:
    """Chỉ ``APP_ENV=production`` mới đẩy: staging nạp bản sao prod (cả sổ đẩy
    lẫn ``notion_page_id`` thật) — lỡ có khoá ở staging cũng không được sửa
    trang Notion của prod hay báo Telegram thật."""
    e = os.environ if env is None else env
    prod = (e.get("APP_ENV") or "").strip().lower() == "production"

    def lay(ten: str) -> str | None:
        return ((e.get(ten) or "").strip() or None) if prod else None

    topic = lay("TELEGRAM_BAO_LOI_THREAD_ID")
    return CauHinh(
        notion_key=lay("NOTION_API_KEY"),
        notion_nguon=lay("BAO_LOI_NOTION_DATA_SOURCE_ID"),
        tg_token=lay("TELEGRAM_BOT_TOKEN"),
        tg_chat=lay("TELEGRAM_BAO_LOI_CHAT_ID"),
        tg_topic=int(topic) if topic and topic.lstrip("-").isdigit() else None,
        link_goc=(lay("BAO_LOI_LINK_GOC") or "https://dr4women.io.vn").rstrip("/"),
    )


# ── Đọc / ghi sổ ───────────────────────────────────────────────────────────

#: ``dau`` = dấu nội dung Notion cần có (dòng xử lý mới nhất + số tệp đã lên).
#: Một chỗ tính duy nhất — khác ``notion_dau`` đã lưu ⇒ phải cập nhật trang.
_DOC = """
SELECT p.id::text AS id, p.clinic_id::text AS clinic_id, p.so, p.gui_luc, p.ho_ten,
       p.vai_tro, p.dang_lam, p.kho_o_buoc, p.anh_huong, p.muc_do, p.man_hinh,
       p.trinh_duyet, p.co_man, p.so_tep_chon, s.full_name AS tai_khoan,
       x.trang_thai, x.ghi_chu AS ghi_chu_xu_ly, x.luc AS xu_ly_luc,
       sx.full_name AS nguoi_xu_ly, t.so AS so_tep,
       d.telegram_luc, d.notion_page_id, k.dau,
       (d.notion_page_id IS NULL OR d.notion_dau IS DISTINCT FROM k.dau) AS can_notion
  FROM public.phieu_bao_loi p
  LEFT JOIN public.staff s ON s.id = p.gui_boi_staff_id
  LEFT JOIN public.phieu_bao_loi_day_ra d ON d.phieu_id = p.id
  LEFT JOIN LATERAL (
        SELECT id, trang_thai, ghi_chu, luc, boi_staff_id
          FROM public.phieu_bao_loi_xu_ly
         WHERE clinic_id = p.clinic_id AND phieu_id = p.id
         ORDER BY luc DESC, id DESC LIMIT 1) x ON true
  LEFT JOIN public.staff sx ON sx.id = x.boi_staff_id
  CROSS JOIN LATERAL (
        SELECT count(*)::int AS so FROM public.phieu_bao_loi_tep
         WHERE clinic_id = p.clinic_id AND phieu_id = p.id) t
  CROSS JOIN LATERAL (
        SELECT 'k' || $4::int || '|' || coalesce(x.id::text, 'moi') || '|' || t.so
               AS dau) k
 WHERE ($1::bool AND d.telegram_luc IS NULL)  -- chưa có dòng sổ ⇒ cũng NULL
    OR ($2::bool AND (d.notion_page_id IS NULL OR d.notion_dau IS DISTINCT FROM k.dau))
 ORDER BY p.gui_luc, p.id
 LIMIT $3
"""


async def _ghi_so_day(pool: asyncpg.Pool, p: dict[str, Any], **cot: Any) -> None:
    """Ghi tiến độ đẩy của một phiếu (tạo dòng sổ nếu chưa có)."""
    ten = list(cot)
    gia = [cot[t] for t in ten]
    gan = ", ".join(f"{t} = ${i + 3}" for i, t in enumerate(ten))
    await pool.execute(
        f"""
        INSERT INTO public.phieu_bao_loi_day_ra (phieu_id, clinic_id, {", ".join(ten)})
        VALUES ($1::uuid, $2::uuid, {", ".join(f"${i + 3}" for i in range(len(ten)))})
        ON CONFLICT (phieu_id) DO UPDATE SET {gan}
        """,
        p["id"],
        p["clinic_id"],
        *gia,
    )


# ── Gửi đi (tách riêng để test thay được) ──────────────────────────────────

#: Mã HTTP nghĩa là CẢ KÊNH đang hỏng (sai khoá, bảng chưa chia sẻ, bị chặn tốc
#: độ, máy chủ sập; 0 = không tới được mạng) → dừng kênh cho hết vòng. Mã khác
#: (400 vì nội dung một phiếu…) chỉ là lỗi của phiếu đó → ghi lỗi, sang phiếu kế.
_MA_CA_KENH = {0, 401, 403, 404, 409, 429}


class GuiRaError(Exception):
    def __init__(self, kenh: str, ma: int, chu: str) -> None:
        super().__init__(f"{kenh} {ma}: {chu}"[:500])
        self.ma = ma
        self.ca_kenh = ma in _MA_CA_KENH or ma >= 500


def _che_khoa(chu: str, ch: CauHinh) -> str:
    """Che khoá trước khi ghi sổ / log — phòng thông điệp lỗi có kèm URL."""
    for khoa in (ch.tg_token, ch.notion_key):
        if khoa:
            chu = chu.replace(khoa, "***")
    return chu


async def _goi_api_ngoai(
    c: httpx.AsyncClient, ch: CauHinh, kenh: str, method: str, url: str, **kw: Any
) -> dict[str, Any]:
    """Một lượt gọi; lỗi mạng / mã ≠ 200 / thân không phải JSON → ``GuiRaError``
    (đã che khoá)."""
    try:
        r = await c.request(method, url, **kw)
        if r.status_code != 200:
            raise GuiRaError(kenh, r.status_code, _che_khoa(r.text[:200], ch))
        than: dict[str, Any] = r.json()
    except httpx.HTTPError as e:
        raise GuiRaError(kenh, 0, _che_khoa(f"{type(e).__name__} {e}", ch)) from None
    except ValueError:
        raise GuiRaError(kenh, 502, "thân trả về không phải JSON") from None
    return than


async def gui_telegram(c: httpx.AsyncClient, ch: CauHinh, chu: str) -> None:
    body: dict[str, Any] = {
        "chat_id": ch.tg_chat,
        "text": chu,
        "disable_web_page_preview": True,
    }
    if ch.tg_topic is not None:
        body["message_thread_id"] = ch.tg_topic
    url = f"https://api.telegram.org/bot{ch.tg_token}/sendMessage"
    await _goi_api_ngoai(c, ch, "telegram", "POST", url, json=body)


def _dau_notion(ch: CauHinh) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {ch.notion_key}",
        "Notion-Version": NOTION_VERSION,
    }


async def tim_trang_notion(
    c: httpx.AsyncClient, ch: CauHinh, phieu_id: str
) -> str | None:
    """Trang đã có của phiếu (theo cột "Mã phiếu"). Gọi TRƯỚC khi tạo: lần trước
    có thể đã tạo xong trên Notion mà chưa kịp ghi sổ — đừng tạo trang thứ hai."""
    than = await _goi_api_ngoai(
        c,
        ch,
        "notion",
        "POST",
        f"{NOTION_API}/data_sources/{ch.notion_nguon}/query",
        headers=_dau_notion(ch),
        json={
            "filter": {"property": "Mã phiếu", "rich_text": {"equals": phieu_id}},
            "page_size": 1,
        },
    )
    kq = than.get("results") or []
    return str(kq[0]["id"]) if kq else None


async def ghi_notion(
    c: httpx.AsyncClient, ch: CauHinh, page_id: str | None, props: dict[str, Any]
) -> str:
    """Tạo trang (``page_id`` rỗng) hoặc cập nhật trang. Trả id trang."""
    if page_id:
        url, method = f"{NOTION_API}/pages/{page_id}", "PATCH"
        body: dict[str, Any] = {"properties": props}
    else:
        url, method = f"{NOTION_API}/pages", "POST"
        body = {
            "parent": {"type": "data_source_id", "data_source_id": ch.notion_nguon},
            "properties": props,
        }
    than = await _goi_api_ngoai(
        c, ch, "notion", method, url, headers=_dau_notion(ch), json=body
    )
    if not than.get("id"):
        raise GuiRaError("notion", 502, "trả 200 mà không có id trang")
    return str(than["id"])


async def trang_notion_da_xoa(c: httpx.AsyncClient, ch: CauHinh, page_id: str) -> bool:
    """Người dùng đã xoá trang này trên Notion chưa? Hỏi sau khi sửa trang bị từ
    chối: thùng rác ⇒ 400, xoá hẳn ⇒ 404 (docs Notion: status-codes, trash-page).
    404 cũng là mã của "mất quyền vào cả bảng" ⇒ chỉ kết luận xoá khi bảng VẪN
    vào được; bảng cũng 404 thì ném — đó là lỗi CẢ KÊNH, không phải của phiếu."""
    try:
        than = await _goi_api_ngoai(
            c,
            ch,
            "notion",
            "GET",
            f"{NOTION_API}/pages/{page_id}",
            headers=_dau_notion(ch),
        )
    except GuiRaError as e:
        if e.ma != 404:
            raise
        await _goi_api_ngoai(
            c,
            ch,
            "notion",
            "GET",
            f"{NOTION_API}/data_sources/{ch.notion_nguon}",
            headers=_dau_notion(ch),
        )
        return True
    return bool(than.get("in_trash") or than.get("archived"))


#: Ghi vào sổ khi trang đã bị xoá — hiện ở cột lỗi Notion, không thử lại nữa.
TRANG_DA_XOA = "Trang Notion đã bị xoá trên Notion — không đẩy phiếu này nữa"


# ── Một vòng ───────────────────────────────────────────────────────────────


async def day_ra_mot_vong(
    pool: asyncpg.Pool, ch: CauHinh | None = None
) -> dict[str, int]:
    """Đẩy tối đa ``LO_MOI_VONG`` phiếu. KHÔNG ném — lỗi ghi vào sổ (đã che
    khoá), vòng sau thử lại. Lỗi CẢ KÊNH (sai khoá, bảng chưa chia sẻ…) thì dừng
    kênh đó cho hết vòng; lỗi của MỘT phiếu thì sang phiếu kế.

    Khoá advisory: hai tiến trình su-kien chồng nhau (lúc deploy) không cùng đẩy
    một phiếu — tránh báo đôi và trang Notion mồ côi."""
    ch = ch or cau_hinh_day_ra()
    dem = {"telegram": 0, "notion": 0, "loi": 0}
    if not (ch.notion or ch.telegram):
        return dem
    try:
        async with pool.acquire() as khoa:
            if not await khoa.fetchval("SELECT pg_try_advisory_lock($1)", _KHOA):
                return dem
            try:
                await _mot_lo(pool, ch, dem)
            finally:
                await khoa.execute("SELECT pg_advisory_unlock($1)", _KHOA)
    except Exception:
        logger.exception("bao_loi_day_ra_loi")
    if any(dem.values()):
        logger.info("bao_loi_day_ra", **dem)
    return dem


#: Số khoá advisory riêng của vòng đẩy này (chọn tay, không trùng chỗ khác).
_KHOA = 20261209300000


async def _mot_lo(pool: asyncpg.Pool, ch: CauHinh, dem: dict[str, int]) -> None:
    rows = await pool.fetch(_DOC, ch.telegram, ch.notion, LO_MOI_VONG, KHUON_NOTION)
    hong: set[str] = set()
    async with httpx.AsyncClient(timeout=10.0) as c:
        for r in rows:
            p = dict(r)
            if ch.telegram and "telegram" not in hong and p["telegram_luc"] is None:
                viec = _day_telegram(c, ch, p)
                await _mot_kenh(pool, p, "telegram", viec, dem, hong)
            if ch.notion and "notion" not in hong and p["can_notion"]:
                await _mot_kenh(pool, p, "notion", _day_notion(c, ch, p), dem, hong)


async def _mot_kenh(
    pool: asyncpg.Pool,
    p: dict[str, Any],
    kenh: str,
    viec: Any,
    dem: dict[str, int],
    hong: set[str],
) -> None:
    """Chạy việc đẩy một kênh của một phiếu; ghi kết quả / lỗi vào sổ."""
    try:
        cot: dict[str, Any] = await viec
    except GuiRaError as e:
        dem["loi"] += 1
        if e.ca_kenh:
            hong.add(kenh)
        await _ghi_so_day(pool, p, **{f"{kenh}_loi": str(e)})
        logger.warning("bao_loi_day_ra_kenh_loi", kenh=kenh, loi=str(e)[:200])
        return
    await _ghi_so_day(pool, p, **{f"{kenh}_loi": None, **cot})
    dem[kenh] += 1


async def _day_telegram(
    c: httpx.AsyncClient, ch: CauHinh, p: dict[str, Any]
) -> dict[str, Any]:
    await gui_telegram(c, ch, tin_telegram(p, ch.link_goc))
    return {"telegram_luc": datetime.now(CLINIC_TZ)}


async def _day_notion(
    c: httpx.AsyncClient, ch: CauHinh, p: dict[str, Any]
) -> dict[str, Any]:
    trang = p["notion_page_id"] or await tim_trang_notion(c, ch, p["id"])
    da_day = {"notion_dau": p["dau"], "notion_luc": datetime.now(CLINIC_TZ)}
    try:
        trang = await ghi_notion(c, ch, trang, thuoc_tinh_notion(p, ch.link_goc))
    except GuiRaError as e:
        # Người dùng xoá trang trên Notion ⇒ tôn trọng: giữ id cũ (không tạo
        # lại), ghi dấu hiện tại (không thử mãi), báo ở cột lỗi. 404 mà không
        # kiểm thì bị coi là lỗi cả kênh ⇒ phiếu cũ đứng đầu chặn mọi phiếu sau.
        co_the_xoa = bool(trang) and e.ma in (400, 404)
        if not (co_the_xoa and await trang_notion_da_xoa(c, ch, str(trang))):
            raise
        return {**da_day, "notion_loi": TRANG_DA_XOA}
    return {"notion_page_id": trang, **da_day}


__all__ = [
    "LO_MOI_VONG",
    "NHIP_GIAY",
    "CauHinh",
    "cau_hinh_day_ra",
    "GuiRaError",
    "day_ra_mot_vong",
    "ghi_notion",
    "gui_telegram",
    "tim_trang_notion",
    "trang_notion_da_xoa",
]
