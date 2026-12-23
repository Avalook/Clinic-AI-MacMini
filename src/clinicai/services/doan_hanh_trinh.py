"""THANH ĐOẠN của dòng hành trình gọn: mỗi đoạn một màu, một TÊN, một cờ bấm dồn.

Tách khỏi `hanh_trinh_khach_service` (tệp ấy đã chạm trần kích thước). ĐỌC THẲNG
các bước của khung đầy đủ, không luật riêng (Tuyền 02/10/2026: "bên trong cái nào
cam thì ngoài cũng cam"). Tên đi kèm từng đoạn vì các bước giữa buổi xếp theo giờ
thật — màn không đoán được đoạn thứ mấy là bước nào.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from clinicai.phieu_kham.hanh_trinh import CHO_LAM, CHO_THU, DA_XONG, DANG_LAM

#: Trạng thái một bước / một đoạn thanh (giao diện map sang màu token).
XONG, DANG, CHO, DOI_TAC, CHUA, KHONG = (
    "xong",
    "dang",
    "cho",
    "doi_tac",
    "chua",
    "khong",
)
#: Thẻ dịch vụ: thêm DOI_TAC (đối tác đã nhận mẫu, chờ kết quả — không giữ khách).
DV_DOI_TAC = "DOI_TAC"

#: Thẻ dịch vụ → màu đoạn (cùng màu viền thẻ ở khung đầy đủ).
_DOAN_THE = {
    DA_XONG: XONG,
    DANG_LAM: DANG,
    CHO_LAM: CHO,
    CHO_THU: CHO,
    DV_DOI_TAC: DOI_TAC,
}

#: Tên NGẮN in trên đoạn (Tuyền chốt 23/12/2026); khung đầy đủ giữ tên dài.
#: Dịch vụ không ở đây: in tên thật của chỉ định.
TEN_NGAN = {
    "CHECK_IN": "Check-in",
    "SINH_HIEU": "Sinh hiệu",
    "TU_VAN": "Tư vấn",
    "KHAM": "Khám",
    "DOC_KQ": "Đọc kết quả",
    "THUOC": "Thuốc",
    "CHECK_OUT": "Check-out",
}


def _cac_doan(
    buoc: list[dict[str, Any]],
) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """(màu, tên, nguồn) từng đoạn: mỗi bước một đoạn, riêng "Làm dịch vụ" mỗi
    thẻ một đoạn."""
    for b in buoc:
        if b["ma"] == "LAM_DV" and b.get("dich_vu"):
            for t in b["dich_vu"]:
                mau = _DOAN_THE.get(t["trang_thai"], CHUA)
                yield mau, t.get("ten") or "Dịch vụ", t
        else:
            yield b["trang_thai"], TEN_NGAN.get(b["ma"]) or b["ten"], b


def dong_gon_doan(buoc: list[dict[str, Any]]) -> dict[str, list[Any]]:
    """Bốn danh sách SONG SONG (cùng độ dài, cùng thứ tự) của dòng gọn."""
    ds = list(_cac_doan(buoc))
    return {
        "doan": [mau for mau, _, _ in ds],
        "doan_ten": [ten for _, ten, _ in ds],
        "doan_bam_don": [bool(x.get("bam_don")) for _, _, x in ds],
        "doan_ly_do": [x.get("bam_don_ly_do") for _, _, x in ds],
    }
