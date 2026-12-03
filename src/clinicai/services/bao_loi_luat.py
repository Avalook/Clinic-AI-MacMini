"""Luật THUẦN của phiếu báo lỗi (03/12/2026) — không DB, không ổ đĩa; test được
riêng. Phần đọc/ghi ở ``bao_loi_service.py``."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from clinicai.api.exceptions import ValidationError
from clinicai.core.clock import iso
from clinicai.services.media_service import sniff_ket_qua
from clinicai.services.nhan_tep_luong import TepDaNhan

#: Như form Notion cũ: 100MB một tệp, 20 tệp một phiếu (trần 20 ép ở Postgres).
TRAN_BYTE = 100 * 1024 * 1024
TOI_DA_TEP = 20

MUC_DO: dict[str, str] = {
    "khong_lam_tiep": "Không làm tiếp được",
    "mat_thoi_gian": "Làm được nhưng mất thời gian",
    "gop_y": "Góp ý",
}
TRANG_THAI: dict[str, str] = {
    "moi": "Mới",
    "dang_sua": "Đang sửa",
    "da_sua": "Đã sửa",
    "bo_qua": "Bỏ qua",
}

_TRAN_CHU = {
    "ho_ten": 200,
    "vai_tro": 100,
    "dang_lam": 4000,
    "kho_o_buoc": 4000,
    "anh_huong": 4000,
    "man_hinh": 2000,
    "trinh_duyet": 1000,
    "co_man": 40,
    "ghi_chu": 2000,
}
_TEN_O = {
    "ho_ten": "Họ tên",
    "vai_tro": "Vai trò",
    "dang_lam": "Bạn đang làm gì",
    "kho_o_buoc": "Khó khăn ở bước nào",
    "anh_huong": "Ảnh hưởng thế nào",
    "ghi_chu": "Ghi chú",
}


def chuan_chu(gia_tri: Any, o: str, *, bat_buoc: bool = False) -> str | None:
    """Chữ người dùng gõ: bỏ khoảng trắng hai đầu; trống → None (hoặc báo nếu bắt
    buộc); dài quá trần → báo bằng tên ô. Không phải chuỗi → coi như trống."""
    chu = gia_tri.strip() if isinstance(gia_tri, str) else ""
    if not chu:
        if bat_buoc:
            raise ValidationError(f"Chưa điền «{_TEN_O.get(o, o)}».")
        return None
    tran = _TRAN_CHU[o]
    if len(chu) > tran:
        if o in _TEN_O:
            raise ValidationError(f"«{_TEN_O[o]}» dài quá {tran} ký tự.")
        # Ngữ cảnh tự thu (URL, trình duyệt) — cắt bớt, không làm hỏng lượt gửi.
        return chu[:tran]
    return chu


def luat_kieu_tep(dau: bytes) -> int:
    """Luật kiểu tệp (gọi khi đang nhận, trên byte đầu): chỉ ẢNH xem được hoặc
    VIDEO. Trả trần byte."""
    mime, _ext, loai = sniff_ket_qua(dau)
    if loai not in ("ANH", "VIDEO") or mime == "application/dicom":
        raise ValidationError(
            "Chỉ gửi được ảnh (JPG/PNG/WEBP/GIF) hoặc video (MP4/MOV)."
        )
    return TRAN_BYTE


def kieu_tep(tep: TepDaNhan) -> tuple[str, str, str]:
    """(mime, đuôi, loại) của tệp đã nhận trọn — kiểm lại sau khi nhận xong."""
    if tep.so_byte <= 0:
        raise ValidationError("Tệp rỗng.")
    luat_kieu_tep(tep.dau)
    if tep.so_byte > TRAN_BYTE:
        raise ValidationError(
            f"Tệp quá lớn. Tối đa {TRAN_BYTE // 1024 // 1024}MB một tệp."
        )
    return sniff_ket_qua(tep.dau)


def ten_goc(ten: str | None) -> str | None:
    """Tên tệp trên máy người gửi — chỉ để HIỆN, không bao giờ làm đường dẫn."""
    if not ten:
        return None
    ten = Path(ten.replace("\\", "/")).name.strip()
    return ten[:255] or None


def tinh_trang_thai(lich_su: list[dict[str, Any]]) -> str:
    """Trạng thái hiện tại từ sổ xử lý (mới nhất trước). Sổ trống = 'moi'."""
    return str(lich_su[0]["trang_thai"]) if lich_su else "moi"


def ghep_phieu(
    rows: list[dict[str, Any]],
    teps: list[dict[str, Any]],
    xu_ly: list[dict[str, Any]],
    trang_thai: str | None,
) -> list[dict[str, Any]]:
    """Ghép phiếu + tệp + sổ xử lý (mới nhất trước) thành hàng cho màn, kèm cờ đã
    tính sẵn (trạng thái, trạng thái để hoàn tác, số tệp đứt)."""
    tep_theo: dict[str, list[dict[str, Any]]] = {}
    for t in teps:
        tep_theo.setdefault(t["phieu_id"], []).append(
            {k: t[k] for k in ("id", "loai", "mime", "ten_goc", "so_byte")}
        )
    so_theo: dict[str, list[dict[str, Any]]] = {}
    for x in xu_ly:
        so_theo.setdefault(x["phieu_id"], []).append(
            {
                "trang_thai": x["trang_thai"],
                "ghi_chu": x["ghi_chu"],
                "luc": iso(x["luc"]),
                "boi": x["boi"],
            }
        )
    ra = []
    for r in rows:
        so = so_theo.get(r["id"], [])
        tt = tinh_trang_thai(so)
        if trang_thai and tt != trang_thai:
            continue
        tep = tep_theo.get(r["id"], [])
        ra.append(
            {
                **r,
                "gui_luc": iso(r["gui_luc"]),
                "muc_do_ten": MUC_DO.get(r["muc_do"], r["muc_do"]),
                "trang_thai": tt,
                "trang_thai_ten": TRANG_THAI[tt],
                # Hoàn tác = trả về trạng thái ngay trước (sổ chỉ thêm).
                "trang_thai_truoc": tinh_trang_thai(so[1:]) if so else None,
                "lich_su": so,
                "tep": tep,
                "thieu_tep": max(int(r["so_tep_chon"]) - len(tep), 0),
            }
        )
    return ra
