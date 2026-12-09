"""ĐẨY PHIẾU BÁO LỖI RA NOTION + TELEGRAM (Tuyền 09/12/2026).

Hệ thống là GỐC (``phieu_bao_loi`` + sổ xử lý). Notion là bản chép để xem —
một dòng mỗi phiếu ở bảng "Theo dõi báo lỗi từ hệ thống Avalix [Dr4women]",
cột trùng các ô trên màn Báo lỗi nhân viên. Telegram là tiếng chuông vào topic
báo lỗi của nhóm — chỉ phiếu MỚI (phiếu có từ trước migration 20261209300000
đã được đánh dấu đã báo).

Chạy mỗi phút trong worker su-kien, KHÔNG ở lượt nhân viên bấm Gửi: Notion
chậm hay sập thì nhân viên không phải chờ. Sổ ``phieu_bao_loi_day_ra`` giữ đã
đẩy tới đâu; lỗi thì vòng sau thử lại. Một chiều: sửa trên Notion không về hệ.

Ảnh/video KHÔNG gửi đi — ảnh màn hình có thể có tên/SĐT khách; chỉ gửi số tệp
và link mở phiếu trên hệ thống.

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

from clinicai.core.clock import CLINIC_TZ, iso
from clinicai.services.bao_loi_luat import MUC_DO, TRANG_THAI

logger = structlog.get_logger()

NHIP_GIAY = 60
#: Phiếu tối đa mỗi vòng — Notion giới hạn ~3 lượt gọi/giây; đẩy bù phiếu cũ
#: lần đầu thì chia ra nhiều phút, không dội.
LO_MOI_VONG = 20
NOTION_API = "https://api.notion.com/v1"
NOTION_VERSION = "2025-09-03"
#: Notion: một khúc rich_text ≤ 2000 ký tự, ≤ 100 khúc một ô.
_KHUC = 2000
_TIN_TOI_DA = 4000  # Telegram trần 4096 ký tự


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
    e = os.environ if env is None else env

    def lay(ten: str) -> str | None:
        return (e.get(ten) or "").strip() or None

    topic = lay("TELEGRAM_BAO_LOI_THREAD_ID")
    return CauHinh(
        notion_key=lay("NOTION_API_KEY"),
        notion_nguon=lay("BAO_LOI_NOTION_DATA_SOURCE_ID"),
        tg_token=lay("TELEGRAM_BOT_TOKEN"),
        tg_chat=lay("TELEGRAM_BAO_LOI_CHAT_ID"),
        tg_topic=int(topic) if topic and topic.lstrip("-").isdigit() else None,
        link_goc=(lay("BAO_LOI_LINK_GOC") or "https://dr4women.io.vn").rstrip("/"),
    )


# ── Luật thuần: phiếu → nội dung gửi đi ─────────────────────────────────────


def _gio_ngay_vn(moc: Any) -> str:
    if not isinstance(moc, datetime):
        return ""
    return moc.astimezone(CLINIC_TZ).strftime("%H:%M %d/%m/%Y")


def _chu_notion(chu: Any) -> list[dict[str, Any]]:
    """Chữ → mảng rich_text của Notion, cắt khúc ≤ 2000 ký tự. Trống → []."""
    s = str(chu or "").strip()
    return [
        {"type": "text", "text": {"content": s[i : i + _KHUC]}}
        for i in range(0, min(len(s), _KHUC * 100), _KHUC)
    ]


def tieu_de(p: dict[str, Any]) -> str:
    """Tên dòng trên Notion: câu "khó ở bước" rút gọn — đọc lướt cột là hiểu."""
    dong = " ".join(str(p.get("kho_o_buoc") or "").split())
    return dong if len(dong) <= 90 else dong[:89] + "…"


def link_phieu(p: dict[str, Any], link_goc: str) -> str:
    return f"{link_goc}/ops?tab=bao-loi&phieu={p['id']}"


def thuoc_tinh_notion(p: dict[str, Any], link_goc: str) -> dict[str, Any]:
    """Phiếu (dòng đọc từ ``_DOC``) → ``properties`` của trang Notion. Tên cột
    khớp đúng bảng đã tạo 09/12 — đổi tên cột trên Notion thì sửa ở đây."""
    tt = p.get("trang_thai") or "moi"
    xu_ly_luc = iso(p.get("xu_ly_luc"))
    return {
        "Name": {"title": _chu_notion(tieu_de(p))},
        "Trạng thái": {"select": {"name": TRANG_THAI.get(tt, tt)}},
        "Mức độ": {"select": {"name": MUC_DO.get(p["muc_do"], p["muc_do"])}},
        "Người báo": {"rich_text": _chu_notion(p.get("ho_ten"))},
        "Vai trò": {"rich_text": _chu_notion(p.get("vai_tro"))},
        "Tài khoản gửi": {"rich_text": _chu_notion(p.get("tai_khoan"))},
        "Gửi lúc": {"date": {"start": iso(p.get("gui_luc"))}},
        "Đang làm": {"rich_text": _chu_notion(p.get("dang_lam"))},
        "Khó ở bước": {"rich_text": _chu_notion(p.get("kho_o_buoc"))},
        "Ảnh hưởng": {"rich_text": _chu_notion(p.get("anh_huong"))},
        "Màn hình": {"rich_text": _chu_notion(p.get("man_hinh"))},
        "Trình duyệt": {"rich_text": _chu_notion(p.get("trinh_duyet"))},
        "Cỡ màn": {"rich_text": _chu_notion(p.get("co_man"))},
        "Số tệp": {"number": int(p.get("so_tep") or 0)},
        "Ghi chú xử lý": {"rich_text": _chu_notion(p.get("ghi_chu_xu_ly"))},
        "Người xử lý": {"rich_text": _chu_notion(p.get("nguoi_xu_ly"))},
        "Xử lý lúc": {"date": {"start": xu_ly_luc} if xu_ly_luc else None},
        "Mở trên hệ thống": {"url": link_phieu(p, link_goc)},
        "Mã phiếu": {"rich_text": _chu_notion(p["id"])},
    }


def tin_telegram(p: dict[str, Any], link_goc: str) -> str:
    """Tin báo phiếu mới — chữ thường (không parse_mode: chữ nhân viên gõ có thể
    chứa ký tự làm hỏng Markdown/HTML của Telegram)."""
    muc = MUC_DO.get(p["muc_do"], p["muc_do"])
    dong = [
        f"🐞 Báo lỗi mới — {muc}",
        " · ".join(
            (
                p.get("ho_ten") or "",
                p.get("vai_tro") or "",
                _gio_ngay_vn(p.get("gui_luc")),
            )
        ),
    ]
    if p.get("man_hinh"):
        dong.append(f"Màn: {p['man_hinh']}")
    for nhan, o in (
        ("Đang làm", "dang_lam"),
        ("Khó ở bước", "kho_o_buoc"),
        ("Ảnh hưởng", "anh_huong"),
    ):
        if p.get(o):
            dong.append(f"{nhan}: {p[o]}")
    if p.get("so_tep_chon"):
        dong.append(f"Kèm {p['so_tep_chon']} ảnh/video (xem trên hệ thống)")
    cuoi = link_phieu(p, link_goc)
    than = "\n".join(dong)
    if len(than) + len(cuoi) + 1 > _TIN_TOI_DA:
        than = than[: _TIN_TOI_DA - len(cuoi) - 2] + "…"
    return f"{than}\n{cuoi}"


# ── Đọc / ghi sổ ───────────────────────────────────────────────────────────

#: ``dau`` = dấu nội dung Notion cần có (dòng xử lý mới nhất + số tệp đã lên).
#: Một chỗ tính duy nhất — khác ``notion_dau`` đã lưu ⇒ phải cập nhật trang.
_DOC = """
SELECT p.id::text AS id, p.clinic_id::text AS clinic_id, p.gui_luc, p.ho_ten,
       p.vai_tro, p.dang_lam, p.kho_o_buoc, p.anh_huong, p.muc_do, p.man_hinh,
       p.trinh_duyet, p.co_man, p.so_tep_chon, s.full_name AS tai_khoan,
       x.trang_thai, x.ghi_chu AS ghi_chu_xu_ly, x.luc AS xu_ly_luc,
       sx.full_name AS nguoi_xu_ly, t.so AS so_tep,
       d.telegram_luc, d.notion_page_id,
       coalesce(x.id::text, 'moi') || '|' || t.so AS dau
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
 WHERE ($1::bool AND d.telegram_luc IS NULL)  -- chưa có dòng sổ ⇒ cũng NULL
    OR ($2::bool AND (d.notion_page_id IS NULL
         OR d.notion_dau IS DISTINCT FROM coalesce(x.id::text, 'moi') || '|' || t.so))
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


async def gui_telegram(c: httpx.AsyncClient, ch: CauHinh, chu: str) -> None:
    body: dict[str, Any] = {
        "chat_id": ch.tg_chat,
        "text": chu,
        "disable_web_page_preview": True,
    }
    if ch.tg_topic is not None:
        body["message_thread_id"] = ch.tg_topic
    r = await c.post(
        f"https://api.telegram.org/bot{ch.tg_token}/sendMessage", json=body
    )
    if r.status_code != 200:
        # Không in token: chỉ mã + mô tả Telegram trả về.
        raise RuntimeError(f"telegram {r.status_code}: {r.text[:200]}")


async def ghi_notion(
    c: httpx.AsyncClient, ch: CauHinh, page_id: str | None, props: dict[str, Any]
) -> str:
    """Tạo trang (``page_id`` rỗng) hoặc cập nhật trang. Trả id trang."""
    dau = {
        "Authorization": f"Bearer {ch.notion_key}",
        "Notion-Version": NOTION_VERSION,
    }
    if page_id:
        r = await c.patch(
            f"{NOTION_API}/pages/{page_id}", headers=dau, json={"properties": props}
        )
    else:
        r = await c.post(
            f"{NOTION_API}/pages",
            headers=dau,
            json={
                "parent": {"type": "data_source_id", "data_source_id": ch.notion_nguon},
                "properties": props,
            },
        )
    if r.status_code != 200:
        raise RuntimeError(f"notion {r.status_code}: {r.text[:200]}")
    return str(r.json()["id"])


# ── Một vòng ───────────────────────────────────────────────────────────────


async def day_ra_mot_vong(
    pool: asyncpg.Pool, ch: CauHinh | None = None
) -> dict[str, int]:
    """Đẩy tối đa ``LO_MOI_VONG`` phiếu. KHÔNG ném — lỗi ghi vào ``loi_cuoi``,
    vòng sau thử lại. Một kênh lỗi thì dừng kênh đó cho hết vòng (sai khoá / bảng
    chưa chia sẻ thì đừng gọi 20 lần một phút)."""
    ch = ch or cau_hinh_day_ra()
    dem = {"telegram": 0, "notion": 0, "loi": 0}
    if not (ch.notion or ch.telegram):
        return dem
    try:
        rows = await pool.fetch(_DOC, ch.telegram, ch.notion, LO_MOI_VONG)
    except Exception:
        logger.exception("bao_loi_day_ra_doc_loi")
        return dem
    tg_hong = notion_hong = False
    async with httpx.AsyncClient(timeout=10.0) as c:
        for r in rows:
            p = dict(r)
            try:
                if ch.telegram and not tg_hong and p["telegram_luc"] is None:
                    try:
                        await gui_telegram(c, ch, tin_telegram(p, ch.link_goc))
                        await _ghi_so_day(pool, p, telegram_luc=datetime.now(CLINIC_TZ))
                        dem["telegram"] += 1
                    except (httpx.HTTPError, RuntimeError) as e:
                        tg_hong = True
                        dem["loi"] += 1
                        await _ghi_so_day(pool, p, loi_cuoi=str(e)[:500])
                        logger.warning("bao_loi_day_telegram_loi", loi=str(e)[:200])
                if ch.notion and not notion_hong:
                    try:
                        trang = await ghi_notion(
                            c,
                            ch,
                            p["notion_page_id"],
                            thuoc_tinh_notion(p, ch.link_goc),
                        )
                        await _ghi_so_day(
                            pool,
                            p,
                            notion_page_id=trang,
                            notion_dau=p["dau"],
                            notion_luc=datetime.now(CLINIC_TZ),
                            loi_cuoi=None,
                        )
                        dem["notion"] += 1
                    except (httpx.HTTPError, RuntimeError, KeyError, ValueError) as e:
                        notion_hong = True
                        dem["loi"] += 1
                        await _ghi_so_day(pool, p, loi_cuoi=str(e)[:500])
                        logger.warning("bao_loi_day_notion_loi", loi=str(e)[:200])
            except Exception:
                logger.exception("bao_loi_day_ra_loi", phieu_id=p["id"])
                dem["loi"] += 1
    if any(dem.values()):
        logger.info("bao_loi_day_ra", **dem)
    return dem


__all__ = [
    "LO_MOI_VONG",
    "NHIP_GIAY",
    "CauHinh",
    "cau_hinh_day_ra",
    "day_ra_mot_vong",
    "thuoc_tinh_notion",
    "tieu_de",
    "tin_telegram",
]
