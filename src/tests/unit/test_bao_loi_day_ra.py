"""Nội dung phiếu báo lỗi gửi ra Notion / Telegram (09/12/2026) — luật thuần."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from clinicai.services.bao_loi_day_ra import (
    cau_hinh_day_ra,
    thuoc_tinh_notion,
    tieu_de,
    tin_telegram,
)

GOC = "https://dr4women.io.vn"


def _p(**kw: Any) -> dict[str, Any]:
    return {
        "id": "11111111-1111-1111-1111-111111111111",
        "gui_luc": datetime(2026, 12, 8, 17, 15, tzinfo=UTC),  # 00:15 09/12 giờ VN
        "ho_ten": "Người thử",
        "vai_tro": "Dược sĩ",
        "tai_khoan": "Tài khoản thử",
        "dang_lam": None,
        "kho_o_buoc": "Khách hoàn thuốc → quầy không nhận lại",
        "anh_huong": "Kiểm kê lệch",
        "muc_do": "khong_lam_tiep",
        "man_hinh": "/pharmacy/inventory",
        "trinh_duyet": "Chrome",
        "co_man": "1920×911",
        "so_tep_chon": 2,
        "so_tep": 1,
        "trang_thai": None,
        "ghi_chu_xu_ly": None,
        "xu_ly_luc": None,
        "nguoi_xu_ly": None,
        **kw,
    }


def test_notion_du_cot_va_dung_nhan_tieng_viet() -> None:
    t = thuoc_tinh_notion(_p(), GOC)
    assert t["Trạng thái"] == {"select": {"name": "Mới"}}
    assert t["Mức độ"] == {"select": {"name": "Không làm tiếp được"}}
    assert t["Người báo"]["rich_text"][0]["text"]["content"] == "Người thử"
    assert t["Số tệp"] == {"number": 1}
    assert t["Đang làm"] == {"rich_text": []}, "ô trống → mảng rỗng, không 'None'"
    assert t["Xử lý lúc"] == {"date": None}
    assert t["Gửi lúc"]["date"]["start"].startswith("2026-12-08T17:15")
    assert t["Mở trên hệ thống"]["url"].endswith("/ops?tab=bao-loi&phieu=" + _p()["id"])


def test_notion_trang_thai_da_xu_ly() -> None:
    luc = datetime(2026, 12, 9, 3, 0, tzinfo=UTC)
    t = thuoc_tinh_notion(
        _p(trang_thai="da_sua", ghi_chu_xu_ly="ok", xu_ly_luc=luc, nguoi_xu_ly="QL"),
        GOC,
    )
    assert t["Trạng thái"] == {"select": {"name": "Đã sửa"}}
    assert t["Xử lý lúc"]["date"]["start"].startswith("2026-12-09T03:00")


def test_chu_dai_cat_khuc_2000() -> None:
    t = thuoc_tinh_notion(_p(kho_o_buoc="a" * 4500), GOC)
    khuc = t["Khó ở bước"]["rich_text"]
    assert [len(k["text"]["content"]) for k in khuc] == [2000, 2000, 500]


def test_tieu_de_gon_mot_dong() -> None:
    assert tieu_de(_p(kho_o_buoc="  dòng 1\n\ndòng   2 ")) == "dòng 1 dòng 2"
    assert len(tieu_de(_p(kho_o_buoc="x" * 300))) == 90


def test_tin_telegram_gio_viet_nam_va_link() -> None:
    tin = tin_telegram(_p(), GOC)
    assert tin.startswith("🐞 Báo lỗi mới — Không làm tiếp được")
    assert "00:15 09/12/2026" in tin
    assert "Đang làm" not in tin, "ô trống thì bỏ dòng"
    assert "Kèm 2 ảnh/video" in tin
    assert tin.endswith(f"{GOC}/ops?tab=bao-loi&phieu={_p()['id']}")


def test_tin_telegram_dai_van_giu_link() -> None:
    tin = tin_telegram(_p(kho_o_buoc="x" * 4000, anh_huong="y" * 4000), GOC)
    assert len(tin) <= 4000
    assert tin.endswith(_p()["id"])


def test_cau_hinh_thieu_thi_tat_va_rac_khong_nem() -> None:
    ch = cau_hinh_day_ra({})
    assert not ch.notion and not ch.telegram
    ch = cau_hinh_day_ra(
        {
            "NOTION_API_KEY": "k",
            "BAO_LOI_NOTION_DATA_SOURCE_ID": "ds",
            "TELEGRAM_BOT_TOKEN": "t",
            "TELEGRAM_BAO_LOI_CHAT_ID": "-1003672911684",
            "TELEGRAM_BAO_LOI_THREAD_ID": "chữ rác",
            "BAO_LOI_LINK_GOC": "https://staging.x/",
        }
    )
    assert ch.notion and ch.telegram
    assert ch.tg_topic is None
    assert ch.link_goc == "https://staging.x"
    assert cau_hinh_day_ra({"TELEGRAM_BAO_LOI_THREAD_ID": "5657"}).tg_topic == 5657
    # Chỉ có khoá Notion chung (đang dùng cho việc khác) thì KHÔNG bật đẩy.
    assert not cau_hinh_day_ra({"NOTION_API_KEY": "k"}).notion
