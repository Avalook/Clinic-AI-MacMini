"""Hai tham số của một cửa không được đọc chung một tên trên URL.

Lỗi thật 22/12/2026: màn Báo cáo tài chính khai ``NgayHoi = Query(None)`` rồi dùng cho
cả ``tu`` lẫn ``den``. FastAPI ghi tên URL vào chính đối tượng ``Query`` ấy, nên ``den``
đọc giá trị của ``tu``: chọn cả tháng mà báo cáo chỉ tính ngày đầu, không báo lỗi gì.
Dùng chung thì khai bằng ``Annotated[..., Query(...)]`` (FastAPI chép riêng từng chỗ).
"""

from __future__ import annotations

from collections import Counter

from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute

from clinicai.main import app


def _tham_so(d: Dependant) -> list[tuple[str, str, str]]:
    """(nơi đọc, tên trên URL / header, tên trong hàm) — kể cả phần phụ thuộc."""
    ds = [
        (noi, p.alias, p.name)
        for noi, nhom in (("query", d.query_params), ("header", d.header_params))
        for p in nhom
    ]
    for con in d.dependencies:
        ds += _tham_so(con)
    return ds


def test_moi_tham_so_doc_dung_ten_cua_no() -> None:
    cua = [r for r in app.routes if isinstance(r, APIRoute)]
    assert len(cua) > 300  # quét rỗng thì test không đo gì
    trung = {
        r.path: ten
        for r in cua
        for (_, ten), so in Counter(
            (noi, ten) for noi, ten, _ in set(_tham_so(r.dependant))
        ).items()
        if so > 1
    }
    assert trung == {}


def test_bao_cao_tai_chinh_doc_ca_hai_dau_khoang_ngay() -> None:
    cua = [
        r
        for r in app.routes
        if isinstance(r, APIRoute) and "/tai-chinh/bao-cao" in r.path
    ]
    assert len(cua) == 6
    for r in cua:
        ten = {p.name: p.alias for p in r.dependant.query_params}
        assert (ten["tu"], ten["den"]) == ("tu", "den"), r.path
