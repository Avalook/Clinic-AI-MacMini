"""Phiếu báo lỗi (03/12/2026) — luật thuần + đường nhận tệp theo luồng với luật
kiểu riêng (video vẫn nhận khi cờ video KẾT QUẢ tắt; trần 100MB ép khi đang nhận).
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from clinicai.api.exceptions import ValidationError
from clinicai.services import bao_loi_luat, nhan_tep_luong
from clinicai.services.bao_loi_luat import (
    TRAN_BYTE,
    chuan_chu,
    ghep_phieu,
    kieu_tep,
    luat_kieu_tep,
    ten_goc,
    tinh_trang_thai,
)
from clinicai.services.nhan_tep_luong import TepDaNhan, nhan_multipart
from tests.unit.test_tep_ket_qua import (
    MP4,
    PDF,
    PNG,
    _con_part,
    _request,
    _than_multipart,
    kho,
)

__all__ = ["kho"]  # fixture dùng lại, không dựng riêng

DICOM = b"\x00" * 128 + b"DICM" + b"\x00" * 32


# ── chữ người gõ ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("rac", [None, "", "   ", 12, ["a"], {"x": 1}])
def test_chu_rac_hay_trong_thanh_none(rac: Any) -> None:
    assert chuan_chu(rac, "dang_lam") is None


def test_chu_bat_buoc_trong_thi_bao_ten_o() -> None:
    with pytest.raises(ValidationError, match="Khó khăn ở bước nào"):
        chuan_chu("  \n ", "kho_o_buoc", bat_buoc=True)


def test_chu_bo_khoang_trang_hai_dau() -> None:
    assert chuan_chu("  Phải tạo phiếu chuyển kho  ", "kho_o_buoc") == (
        "Phải tạo phiếu chuyển kho"
    )


def test_o_nguoi_go_dai_qua_thi_bao_khong_cat_lang() -> None:
    with pytest.raises(ValidationError, match="Họ tên"):
        chuan_chu("a" * 201, "ho_ten")


def test_ngu_canh_tu_thu_dai_qua_thi_cat_khong_lam_hong_luot_gui() -> None:
    assert chuan_chu("x" * 5000, "man_hinh") == "x" * 2000


# ── kiểu tệp ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("dau", [PNG, MP4])
def test_nhan_anh_va_video(dau: bytes) -> None:
    assert luat_kieu_tep(dau) == TRAN_BYTE


@pytest.mark.parametrize("dau", [PDF, DICOM, b"MZ\x90\x00" + b"\x00" * 40])
def test_tu_choi_pdf_dicom_va_tep_la(dau: bytes) -> None:
    with pytest.raises(ValidationError):
        luat_kieu_tep(dau)


def _tep(dau: bytes, so_byte: int) -> TepDaNhan:
    return TepDaNhan(duong=Path("/x"), so_byte=so_byte, sha256="", dau=dau, ten=None)


def test_kieu_tep_rong_va_qua_tran() -> None:
    with pytest.raises(ValidationError, match="rỗng"):
        kieu_tep(_tep(PNG, 0))
    with pytest.raises(ValidationError, match="100MB"):
        kieu_tep(_tep(MP4, TRAN_BYTE + 1))
    assert kieu_tep(_tep(MP4, TRAN_BYTE))[2] == "VIDEO"


@pytest.mark.parametrize(
    ("ten", "ra"),
    [
        (None, None),
        ("", None),
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\a\\Desktop\\loi.png", "loi.png"),
        ("ảnh lỗi quầy.png", "ảnh lỗi quầy.png"),
        ("/", None),
    ],
)
def test_ten_goc_chi_lay_ten_khong_lay_duong(ten: str | None, ra: str | None) -> None:
    assert ten_goc(ten) == ra


# ── trạng thái tính ra từ sổ xử lý ───────────────────────────────────────────


def _luc(phut: int) -> datetime:
    return datetime(2026, 12, 3, 9, phut, tzinfo=UTC)


def _phieu(pid: str, so_tep_chon: int = 0) -> dict[str, Any]:
    return {
        "id": pid,
        "gui_luc": _luc(0),
        "muc_do": "gop_y",
        "so_tep_chon": so_tep_chon,
    }


def _so(pid: str, tt: str, phut: int, ghi_chu: str | None = None) -> dict[str, Any]:
    return {
        "phieu_id": pid,
        "trang_thai": tt,
        "ghi_chu": ghi_chu,
        "luc": _luc(phut),
        "boi": "QL",
    }


def test_so_trong_la_moi() -> None:
    assert tinh_trang_thai([]) == "moi"


def test_ghep_phieu_tinh_trang_thai_hoan_tac_va_tep_dut() -> None:
    xu_ly = [_so("a", "da_sua", 5), _so("a", "dang_sua", 2)]  # mới nhất trước
    teps = [
        {
            "phieu_id": "a",
            "id": "t1",
            "loai": "ANH",
            "mime": "image/png",
            "ten_goc": "a.png",
            "so_byte": 10,
        },
    ]
    ds = ghep_phieu([_phieu("a", 3), _phieu("b")], teps, xu_ly, None)
    a, b = ds
    assert a["trang_thai"] == "da_sua" and a["trang_thai_ten"] == "Đã sửa"
    assert a["trang_thai_truoc"] == "dang_sua"
    assert a["thieu_tep"] == 2 and [t["id"] for t in a["tep"]] == ["t1"]
    assert b["trang_thai"] == "moi" and b["trang_thai_truoc"] is None
    assert b["thieu_tep"] == 0 and b["muc_do_ten"] == "Góp ý"
    # Một dòng sổ duy nhất → hoàn tác về 'moi'.
    mot = ghep_phieu([_phieu("c")], [], [{**xu_ly[0], "phieu_id": "c"}], None)
    assert mot[0]["trang_thai_truoc"] == "moi"


def test_loc_theo_trang_thai_tinh_ra() -> None:
    xu_ly = [_so("a", "bo_qua", 1, "không phải lỗi")]
    rows = [_phieu("a"), _phieu("b")]
    assert [p["id"] for p in ghep_phieu(rows, [], xu_ly, "moi")] == ["b"]
    assert [p["id"] for p in ghep_phieu(rows, [], xu_ly, "bo_qua")] == ["a"]


# ── nhận theo luồng với luật kiểu riêng ──────────────────────────────────────


@pytest.mark.asyncio
async def test_video_van_nhan_khi_co_video_ket_qua_tat(
    kho: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cờ KET_QUA_VIDEO_UPLOAD_ENABLED là của video KẾT QUẢ KHÁM — không được chặn
    video báo lỗi. Ngược lại, không truyền luật riêng thì cờ vẫn chặn như cũ."""
    monkeypatch.setattr(nhan_tep_luong, "KET_QUA_VIDEO_UPLOAD_ENABLED", False)
    data = MP4 + b"\x01" * 20000
    _, tep = await nhan_multipart(
        _request(_than_multipart({}, ("quay-man.mp4", data))),
        luat_kieu=luat_kieu_tep,
    )
    assert tep.duong.read_bytes() == data
    assert tep.sha256 == hashlib.sha256(data).hexdigest()
    tep.duong.unlink()
    with pytest.raises(ValidationError, match="Video kết quả"):
        await nhan_multipart(_request(_than_multipart({}, ("v.mp4", data))))
    assert _con_part(kho) == []


@pytest.mark.asyncio
async def test_qua_tran_bi_cat_khi_dang_nhan_va_khong_de_rac(
    kho: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Trần ép TRONG LÚC nhận (khúc ghi 4MB): tệp 9MB với trần 5MB hỏng trước khi
    nhận hết, tệp .part bị xoá."""
    monkeypatch.setattr(bao_loi_luat, "TRAN_BYTE", 5 * 1024 * 1024)
    data = PNG + b"\x02" * (9 * 1024 * 1024)
    with pytest.raises(ValidationError, match="quá lớn"):
        await nhan_multipart(
            _request(_than_multipart({}, ("to.png", data))),
            luat_kieu=bao_loi_luat.luat_kieu_tep,
        )
    assert _con_part(kho) == []


@pytest.mark.asyncio
async def test_pdf_bi_tu_choi_ngay_byte_dau(kho: Path) -> None:
    with pytest.raises(ValidationError, match="Chỉ gửi được"):
        await nhan_multipart(
            _request(_than_multipart({}, ("a.pdf", PDF + b"\x00" * 20000))),
            luat_kieu=luat_kieu_tep,
        )
    assert _con_part(kho) == []
