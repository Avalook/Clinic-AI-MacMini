"""Các bên nhận sự kiện. Thêm một bên nhận = thêm một file ở đây + một dòng
trong danh mục sự kiện. KHÔNG sửa module phát."""

from clinicai.events.consumers import (
    chuong,
    chuong_nhan_cheo,
    cong_no,
    dieu_tri,
    doi_tac,
    dong_thoi_gian,
    hanh_trinh,
    lieu_trinh_sap_het,
    nhac_tai_kham,
    nhac_viec,
    so_doanh_thu,
    so_nghia_vu,
    so_no,
    trach_nhiem,
    vat_tu_ban,
    vong_doc,
)

__all__ = [
    "chuong",
    "chuong_nhan_cheo",
    "cong_no",
    "dieu_tri",
    "doi_tac",
    "dong_thoi_gian",
    "hanh_trinh",
    "lieu_trinh_sap_het",
    "nhac_tai_kham",
    "nhac_viec",
    "so_doanh_thu",
    "so_nghia_vu",
    "so_no",
    "trach_nhiem",
    "vat_tu_ban",
    "vong_doc",
]
