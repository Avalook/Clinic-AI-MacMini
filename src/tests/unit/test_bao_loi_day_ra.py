"""Nội dung phiếu báo lỗi gửi ra Notion / Telegram (09/12/2026) — luật thuần."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from clinicai.services.bao_loi_day_ra import GuiRaError, _che_khoa, cau_hinh_day_ra
from clinicai.services.bao_loi_noi_dung import (
    O_TEP,
    thuoc_tinh_notion,
    tieu_de,
    tin_telegram,
)

GOC = "https://dr4women.io.vn"


def _p(**kw: Any) -> dict[str, Any]:
    return {
        "id": "11111111-1111-1111-1111-111111111111",
        "so": 5,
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
    # Tên cột = nhãn ô trên form báo lỗi (Tuyền 09/12); phiếu mới = "Chưa sửa".
    assert t["Trạng thái xử lý"] == {"select": {"name": "Chưa sửa"}}
    assert t["Mức độ ảnh hưởng"] == {"select": {"name": "Không làm tiếp được"}}
    assert t["Người báo lỗi"]["rich_text"][0]["text"]["content"] == "Người thử"
    assert t["Bạn đang làm việc gì?"] == {"rich_text": []}, "ô trống → mảng rỗng"
    # 17:15 UTC = 00:15 giờ VN hôm sau; ghi giờ VN + múi, Notion hiện đúng giờ VN.
    assert t["Gửi lúc"] == {
        "date": {"start": "2026-12-09T00:15:00", "time_zone": "Asia/Ho_Chi_Minh"}
    }
    assert t["Mở trên hệ thống"]["url"].endswith("/ops?tab=bao-loi&phieu=" + _p()["id"])
    for bo in (
        "Tài khoản gửi",
        "Trình duyệt",
        "Cỡ màn",
        "Ghi chú xử lý",
        "Xử lý xong lúc",
    ):
        assert bo not in t, f"cột {bo} Tuyền đã xoá trên Notion — gửi thì Notion 400"


def test_sua_trang_khong_dung_o_tep() -> None:
    """Ô tệp chỉ do vòng tải tệp (day-tep) ghi. Vòng su-kien mà gửi ô này (dù
    rỗng) là mỗi lần đổi trạng thái lại XOÁ ảnh đã gắn trên Notion."""
    assert O_TEP not in thuoc_tinh_notion(_p(), GOC)
    assert O_TEP not in thuoc_tinh_notion(_p(so_tep=0), GOC)


def test_notion_da_sua_van_ghi_nguoi_xu_ly() -> None:
    luc = datetime(2026, 12, 9, 3, 0, tzinfo=UTC)
    t = thuoc_tinh_notion(
        _p(trang_thai="da_sua", xu_ly_luc=luc, nguoi_xu_ly="QL"),
        GOC,
    )
    assert t["Trạng thái xử lý"] == {"select": {"name": "Đã sửa"}}
    assert t["Người xử lý"]["rich_text"][0]["text"]["content"] == "QL"
    assert "Xử lý xong lúc" not in t, "Tuyền xoá cột này trên Notion 10/12"


def test_chu_dai_cat_khuc_2000() -> None:
    t = thuoc_tinh_notion(_p(kho_o_buoc="a" * 4500), GOC)
    khuc = t["Bạn gặp khó khăn ở bước nào?"]["rich_text"]
    assert [len(k["text"]["content"]) for k in khuc] == [2000, 2000, 500]


def test_tieu_de_so_thu_tu_va_gio_gui_viet_nam() -> None:
    # Mẫu Tuyền đặt trên Notion 10/12: "Báo lỗi số 001 ngày 30/08/26 lúc 00:15".
    t = thuoc_tinh_notion(_p(so=1), GOC)
    ten = t["Name"]["title"][0]["text"]["content"]
    assert ten == "Báo lỗi số 001 ngày 09/12/26 lúc 00:15", "17:15 UTC = 00:15 VN"
    assert tieu_de(_p(so=42)) == "Báo lỗi số 042 ngày 09/12/26 lúc 00:15"
    assert tieu_de(_p(so=1234)).startswith("Báo lỗi số 1234 ngày"), "≥1000 đủ số"
    assert tieu_de(_p(so=7, gui_luc=None)) == "Báo lỗi số 007", "thiếu giờ: không ném"
    assert t["Bạn gặp khó khăn ở bước nào?"]["rich_text"], "nội dung ở cột riêng"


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


DU = {
    "APP_ENV": "production",
    "NOTION_API_KEY": "k",
    "BAO_LOI_NOTION_DATA_SOURCE_ID": "ds",
    "TELEGRAM_BOT_TOKEN": "t",
    "TELEGRAM_BAO_LOI_CHAT_ID": "-1003672911684",
    "TELEGRAM_BAO_LOI_THREAD_ID": "5657",
}


def test_cau_hinh_thieu_thi_tat_va_rac_khong_nem() -> None:
    ch = cau_hinh_day_ra({"APP_ENV": "production"})
    assert not ch.notion and not ch.telegram
    ch = cau_hinh_day_ra({**DU, "BAO_LOI_LINK_GOC": "https://x/"})
    assert ch.notion and ch.telegram and ch.tg_topic == 5657
    assert ch.link_goc == "https://x"
    assert cau_hinh_day_ra({**DU, "TELEGRAM_BAO_LOI_THREAD_ID": "rác"}).tg_topic is None
    # Chỉ có khoá Notion chung (đang dùng cho việc khác) thì KHÔNG bật đẩy.
    chung = {"APP_ENV": "production", "NOTION_API_KEY": "k"}
    assert not cau_hinh_day_ra(chung).notion


def test_staging_co_khoa_van_khong_day() -> None:
    """Staging nạp bản sao prod (cả notion_page_id thật) — lỡ có khoá cũng tắt."""
    for env in ("staging", "dev", "", "Production-copy"):
        ch = cau_hinh_day_ra({**DU, "APP_ENV": env})
        assert not ch.notion and not ch.telegram, env
    assert cau_hinh_day_ra({**DU, "APP_ENV": " Production "}).notion


def test_loi_ca_kenh_hay_loi_mot_phieu() -> None:
    for ma in (0, 401, 403, 404, 429, 500, 503):
        assert GuiRaError("notion", ma, "x").ca_kenh, ma
    for ma in (400, 413, 422):
        assert not GuiRaError("notion", ma, "x").ca_kenh, ma
    assert len(str(GuiRaError("notion", 400, "x" * 2000))) <= 500


def test_che_khoa_trong_loi() -> None:
    ch = cau_hinh_day_ra({**DU, "TELEGRAM_BOT_TOKEN": "123:BI-MAT"})
    url = "https://api.telegram.org/bot123:BI-MAT/sendMessage"
    chu = _che_khoa(f"ConnectError {url}", ch)
    assert "BI-MAT" not in chu and "***" in chu
