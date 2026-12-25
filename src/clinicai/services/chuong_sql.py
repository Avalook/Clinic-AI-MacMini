"""Câu lấy 50 thông báo đầu của chuông — `ThongBaoService.cua_toi` dùng.

$1 phòng khám · $2 các vai của tôi · $3 tôi.

Chuông kêu là mọi tab hỏi cùng lúc, nên câu này phải DỪNG SỚM: mỗi vai đi dọc chỉ
mục `ix_thong_bao_mo_theo_vai` từ khẩn/mới tới cũ, đủ 50 thì thôi; đích danh tôi đi
`ix_thong_bao_mo_theo_nguoi`. `ORDER BY` và điều kiện `da_xu_ly_luc IS NULL` phải
trùng từng chữ với chỉ mục, lệch là Postgres quay về quét cả bảng.
"""

from __future__ import annotations


def _toi_thay(t: str) -> str:
    """Hàng còn mở, tôi chưa ẩn, và chưa hết hạn."""
    return f"""{t}.clinic_id = $1::uuid
        AND {t}.da_xu_ly_luc IS NULL
        AND NOT EXISTS (
            SELECT 1 FROM public.thong_bao_an_cua_toi a
             WHERE a.clinic_id = {t}.clinic_id AND a.staff_id = $3::uuid
               AND a.thong_bao_id = {t}.id)
        -- "Chỉ định bị bỏ" không có nút Xong: hết ngày thì thôi hiện (việc của
        -- buổi khám ấy) — sổ vẫn giữ ở Lịch sử sửa.
        AND NOT ({t}.nguon = 'bo_chi_dinh'
                 AND {t}.tao_luc < (date_trunc(
                         'day', now() AT TIME ZONE 'Asia/Ho_Chi_Minh')
                     AT TIME ZONE 'Asia/Ho_Chi_Minh'))"""


def _khong_co_hang_truoc(gui_cho_toi: str) -> str:
    """Không có hàng CÙNG SỰ VIỆC, tới trước, mà tôi cũng thấy.

    Không có mã nguồn thì không gộp: `b.nguon_id = t.nguon_id` với NULL luôn sai.
    """
    return f"""NOT EXISTS (
            SELECT 1 FROM public.thong_bao b
             WHERE b.nguon = t.nguon AND b.nguon_id = t.nguon_id
               AND b.tieu_de = t.tieu_de AND b.noi_dung = t.noi_dung
               AND (b.tao_luc, b.id) < (t.tao_luc, t.id)
               AND {gui_cho_toi}
               AND {_toi_thay("b")})"""


#: Hai lần tra thay vì một `OR`: mỗi lần khớp đúng một chỉ mục duy nhất một phần
#: đang có (`uq_thong_bao_dang_mo`, `uq_thong_bao_dang_mo_nguoi`).
_DAU_NHOM = (
    _khong_co_hang_truoc(
        "b.vai_nhan IS NOT NULL"
        " AND (b.vai_nhan = ANY($2::text[]) OR b.nguoi_nhan_staff_id = $3::uuid)"
    )
    + "\n        AND "
    + _khong_co_hang_truoc("b.vai_nhan IS NULL AND b.nguoi_nhan_staff_id = $3::uuid")
)


def _nam_muoi_dau(gui_cho_toi: str) -> str:
    return f"""
    SELECT t.* FROM public.thong_bao t
     WHERE {gui_cho_toi}
        AND {_toi_thay("t")}
        AND {_DAU_NHOM}
     ORDER BY (t.muc_do = 'KHAN') DESC, t.tao_luc DESC
     LIMIT 50"""


CHUONG_50_DAU_SQL = f"""
SELECT x.* FROM (
    SELECT v.* FROM unnest($2::text[]) AS vai(ma)
     CROSS JOIN LATERAL ({_nam_muoi_dau("t.vai_nhan = vai.ma")}) v
    UNION ALL
    -- Hàng ghi cả vai của tôi lẫn tên tôi: nhánh trên đã lấy.
    SELECT n.* FROM ({
    _nam_muoi_dau(
        "t.nguoi_nhan_staff_id = $3::uuid"
        " AND (t.vai_nhan IS NULL OR t.vai_nhan <> ALL($2::text[]))"
    )
}) n
) x
 ORDER BY (x.muc_do = 'KHAN') DESC, x.tao_luc DESC
 LIMIT 50
"""
