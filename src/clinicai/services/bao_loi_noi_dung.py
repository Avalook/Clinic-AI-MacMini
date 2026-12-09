"""Phiếu báo lỗi → nội dung gửi ra Notion / Telegram (09/12/2026). Luật THUẦN —
không mạng, không DB; phần gửi + sổ đồng bộ ở ``bao_loi_day_ra.py``."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from clinicai.core.clock import CLINIC_TZ
from clinicai.services.bao_loi_luat import MUC_DO, TRANG_THAI

#: Số khuôn cột Notion — nằm trong dấu đồng bộ (``bao_loi_day_ra._DOC``): tăng nó
#: thì mọi trang đã ghi bằng khuôn cũ được SỬA lại đúng một lần.
KHUON_NOTION = 2
#: Notion: một khúc rich_text ≤ 2000 ký tự, ≤ 100 khúc một ô.
_KHUC = 2000
_TIN_TOI_DA = 4000  # Telegram trần 4096 ký tự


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


def _ngay_notion(moc: Any) -> dict[str, str] | None:
    """Mốc giờ → ô ngày Notion theo GIỜ VIỆT NAM. Gửi kèm offset thì Notion hiện
    theo UTC ("8:58 (UTC)" — Tuyền 09/12); có ``time_zone`` thì ``start`` phải
    KHÔNG có offset (docs Notion: page-property-values › date)."""
    if not isinstance(moc, datetime):
        return None
    gio_vn = moc.astimezone(CLINIC_TZ).replace(tzinfo=None, microsecond=0)
    return {"start": gio_vn.isoformat(), "time_zone": str(CLINIC_TZ)}


def _o_tep(p: dict[str, Any], link_goc: str) -> list[dict[str, Any]]:
    """Ô "Hình ảnh / video": KHÔNG gửi tệp ra Notion (Tuyền chốt 09/12 — ảnh
    lỗi có thể chụp dữ liệu khách), chỉ số tệp + link mở trên hệ thống."""
    so = int(p.get("so_tep") or 0)
    if not so:
        return [{"type": "text", "text": {"content": "Không có"}}]
    link = {"url": link_phieu(p, link_goc)}
    chu = f"{so} ảnh/video — mở trên hệ thống"
    return [{"type": "text", "text": {"content": chu, "link": link}}]


#: Nhãn trạng thái TRÊN NOTION — Tuyền đặt "Chưa sửa" cho phiếu mới (09/12).
_TRANG_THAI_NOTION = {**TRANG_THAI, "moi": "Chưa sửa"}


def thuoc_tinh_notion(p: dict[str, Any], link_goc: str) -> dict[str, Any]:
    """Phiếu (dòng đọc ở ``bao_loi_day_ra._DOC``) → ``properties`` của trang
    Notion. Tên cột = nhãn ô trên form báo lỗi (Tuyền 09/12). Đổi tên cột trên
    Notion thì sửa ở đây VÀ tăng ``KHUON_NOTION`` để trang cũ được ghi lại."""
    tt = p.get("trang_thai") or "moi"
    xong = p.get("xu_ly_luc") if tt == "da_sua" else None
    return {
        "Name": {"title": _chu_notion(tieu_de(p))},
        "Người báo lỗi": {"rich_text": _chu_notion(p.get("ho_ten"))},
        "Vai trò": {"rich_text": _chu_notion(p.get("vai_tro"))},
        "Bạn đang làm việc gì?": {"rich_text": _chu_notion(p.get("dang_lam"))},
        "Bạn gặp khó khăn ở bước nào?": {"rich_text": _chu_notion(p.get("kho_o_buoc"))},
        "Ảnh hưởng thế nào đến công việc?": {
            "rich_text": _chu_notion(p.get("anh_huong"))
        },
        "Mức độ ảnh hưởng": {"select": {"name": MUC_DO.get(p["muc_do"], p["muc_do"])}},
        "Hình ảnh / video ghi lại lỗi": {"rich_text": _o_tep(p, link_goc)},
        "Người xử lý": {"rich_text": _chu_notion(p.get("nguoi_xu_ly"))},
        "Trạng thái xử lý": {"select": {"name": _TRANG_THAI_NOTION.get(tt, tt)}},
        "Xử lý xong lúc": {"date": _ngay_notion(xong)},
        "Gửi lúc": {"date": _ngay_notion(p.get("gui_luc"))},
        "Màn hình": {"rich_text": _chu_notion(p.get("man_hinh"))},
        "Mở trên hệ thống": {"url": link_phieu(p, link_goc)},
        "Mã phiếu": {"rich_text": _chu_notion(p["id"])},
    }


def tin_telegram(p: dict[str, Any], link_goc: str) -> str:
    """Tin báo phiếu mới — chữ thường (không parse_mode: chữ nhân viên gõ có thể
    chứa ký tự làm hỏng Markdown/HTML của Telegram)."""
    muc = MUC_DO.get(p["muc_do"], p["muc_do"])
    ai = (p.get("ho_ten") or "", p.get("vai_tro") or "", _gio_ngay_vn(p.get("gui_luc")))
    dong = [f"🐞 Báo lỗi mới — {muc}", " · ".join(ai)]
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


__all__ = [
    "KHUON_NOTION",
    "link_phieu",
    "thuoc_tinh_notion",
    "tieu_de",
    "tin_telegram",
]
