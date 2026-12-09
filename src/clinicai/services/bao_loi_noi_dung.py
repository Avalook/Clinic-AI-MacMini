"""Phiếu báo lỗi → nội dung gửi ra Notion / Telegram (09/12/2026). Luật THUẦN —
không mạng, không DB; phần gửi + sổ đồng bộ ở ``bao_loi_day_ra.py``."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from clinicai.core.clock import CLINIC_TZ, iso
from clinicai.services.bao_loi_luat import MUC_DO, TRANG_THAI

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


def thuoc_tinh_notion(p: dict[str, Any], link_goc: str) -> dict[str, Any]:
    """Phiếu (dòng đọc ở ``bao_loi_day_ra._DOC``) → ``properties`` của trang
    Notion. Tên cột khớp đúng bảng đã tạo 09/12 — đổi tên cột trên Notion thì
    sửa ở đây."""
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


__all__ = ["link_phieu", "thuoc_tinh_notion", "tieu_de", "tin_telegram"]
