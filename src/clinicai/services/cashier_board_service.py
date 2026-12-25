"""Bảng thu ngân — MỘT vòng mạng thay cho hai đợt PostgREST.

VÌ SAO CHUYỂN XUỐNG ĐÂY.

Màn thu ngân trước đây đọc qua PostgREST theo hai đợt NỐI TIẾP: đợt một lấy lượt
khám hôm nay, đợt hai lấy xét nghiệm / dịch vụ / đơn thuốc / bảng giá / thanh
toán *theo id lấy được từ đợt một*. Đo ngày 04/08/2026 từ chính máy Mac mini:

    một truy vấn PostgREST   ~210ms
    một vòng Postgres         ~73ms   (kết nối sẵn trong pool)

Hai đợt PostgREST ≈ 420ms ngồi chờ, mỗi lần thu ngân mở màn hình. Gộp thành một
câu SQL đi qua asyncpg thì còn ~73ms — và thu ngân là người bấm màn này nhiều
lần nhất trong ngày.

LUẬT ĐI THEO, KHÔNG Ở LẠI.

Ba luật vốn nằm trong TSX được chuyển xuống cùng, đúng nguyên tắc của dự án
(logic ở backend, TSX chỉ vẽ):

  1. Khách hiện khi BÁC SĨ ĐÃ KHÁM XONG (`moc_kham_xong`), HOẶC ngay khi có
     chỉ định (ô dịch vụ) / có đơn thuốc (ô thuốc) — Tuyền chốt 24/09/2026:
     khách trả tiền trong lúc phiên bác sĩ còn mở. Cùng luật với lệnh thu
     (`payment_service._kiem_luot_thu(can_kham_xong=False)`).
  2. Tên dịch vụ/thuốc phải CHUẨN HOÁ trước khi tra bảng giá — bỏ đường link
     dính trong tên, gộp khoảng trắng, bỏ ngoặc. Không chuẩn hoá thì "Siêu âm
     (https://...)" không khớp dòng giá nào và thu ngân thấy giá trống.
  3. Tiền khám lấy từ dịch vụ của lịch hẹn, đứng đầu danh sách.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

import asyncpg
import structlog

from clinicai.api.identity import ClinicRole, StaffIdentity
from clinicai.core.clock import CLINIC_TZ, doc_ngay_xem, hom_nay_vn
from clinicai.permissions.can import can
from clinicai.services.anh_chuyen_khoan_service import anh_cua_cac_lan_thu
from clinicai.services.cashier_scope_service import visible_refunds
from clinicai.services.chot_0d import da_chot_0d, doc_chot_0d
from clinicai.services.co_so_bao_cao import sql_cua_co_so_ngung
from clinicai.services.doi_hinh_thuc_service import trang_thai_doi
from clinicai.services.hoa_don_cong_ty_service import cong_ty_cua_khach
from clinicai.services.hoan_tac_service import tien_thua_cua_luot
from clinicai.services.hoan_tien_service import hoan_cua_cac_lan_thu
from clinicai.services.moc_kham_xong import kham_xong_sql
from clinicai.services.phan_thu import doc_phan_db, so_tien_chuyen_khoan
from clinicai.services.quay_gon import bo_luot_khong_hien
from clinicai.services.so_sua_chi_dinh_service import da_bo_cua_cac_luot

if TYPE_CHECKING:
    from clinicai.services.bill_service import HoaDon

logger = structlog.get_logger()

CASHIER_ROLES: frozenset[ClinicRole] = frozenset(
    {
        # Lễ tân kiêm thu ngân ở Kim Ngưu (Tuyền 16/09/2026).
        ClinicRole.RECEPTION,
        ClinicRole.CASHIER,
        ClinicRole.CASHIER_THUOC,
        ClinicRole.CASHIER_DV,
        # Dược sĩ đứng quầy thu tiền thuốc (Tuyền chốt 23/09, rà quyền nhóm 6).
        ClinicRole.PHARMACIST,
        ClinicRole.MANAGEMENT,
    }
)

_LINK = re.compile(r"\(https?://[^)]*\)?", re.IGNORECASE)
_LINK_SPACED = re.compile(r"\s*\(https?://[^)]*\)?", re.IGNORECASE)
_SPACES = re.compile(r"\s+")


def norm_name(s: str | None) -> str:
    """Khoá tra bảng giá. Bản sao 1-1 của normName() bên TSX.

    Đường link bị dính vào tên dịch vụ khi nhập liệu là chuyện thường xảy ra
    (dán từ Zalo). Không bỏ nó ra thì tên không khớp dòng giá nào, và màn thu
    ngân hiện giá trống — trông như chưa khai giá chứ không như lỗi dữ liệu.
    """
    out = (s or "").lower()
    out = _LINK.sub("", out)
    out = out.replace("(", " ").replace(")", " ")
    return _SPACES.sub(" ", out).strip()


def clean_name(s: str | None) -> str:
    """Tên để HIỆN RA (giữ nguyên hoa/thường), chỉ bỏ link."""
    return _LINK_SPACED.sub("", s or "").strip()


#: LƯỢT CŨ CÒN TỒN Ở QUẦY (chỉ khi xem HÔM NAY). Đo trên prod 13/10/2026: bỏ
#: `LIMIT 300` mà lấy MỌI lượt cũ có đơn thuốc chưa mua thì kéo 7.539 lượt vào
#: bảng — 7.208 lượt đã đóng từ trước 30 ngày (lịch sử Notion / khách không mua
#: thuốc) — JSON 17 MB, mỗi lần tải ~40s. Khách tồn THẬT (chỉ định chưa thu, CK
#: chưa về) chỉ ~55 lượt. Luật: lượt CHƯA VỀ giữ mọi tuổi (đang kẹt ở quầy);
#: lượt ĐÃ VỀ chỉ còn hiện khi tồn thật trong CU_DA_VE_SO_NGAY ngày, còn "chỉ có
#: đơn thuốc chưa mua" thì CU_DON_THUOC_SO_NGAY ngày (khách ghé mua lại hôm sau).
#: Nợ đã ghi có đường riêng (`cong_no`), không phụ thuộc các luật này.
CU_DA_VE_SO_NGAY = 30
CU_DON_THUOC_SO_NGAY = 7
#: Chặn cứng cho vế "đã về" để lỗi dữ liệu không làm bảng nổ lần nữa; vượt thì
#: `board()` ghi cảnh báo (xem `CU_TRAN_CANH_BAO`).
CU_DA_VE_TRAN = 400
CU_TRAN_CANH_BAO = 600
_LUOT_CU_DA_VE = (
    "(old.closed_at IS NOT NULL OR old.status IN ('FINALIZED','AMENDED','INCOMPLETE'))"
)
_CU_CHI_DINH = """EXISTS(SELECT 1 FROM public.service_order so
                   WHERE so.clinic_id=old.clinic_id AND so.visit_id=old.visit_id
                     AND so.selection_status IN ('PENDING','SELECTED')
                     AND so.exec_status NOT IN ('draft','cancelled')
                     AND NOT EXISTS(SELECT 1 FROM public.payment_bill_line bl
                       JOIN public.payment_cycle pc ON pc.clinic_id=bl.clinic_id
                         AND pc.payment_cycle_id=bl.payment_cycle_id
                       WHERE bl.clinic_id=so.clinic_id
                         AND bl.source_type='service_order'
                         AND bl.source_id=so.id::text
                         AND pc.status IN ('PAID','PENDING_VERIFICATION'))
                     -- ĐỐI TÁC TỰ THU không bao giờ có phiếu thu của phòng khám
                     -- (FinanceGate: mọi dòng giá EXTERNAL_PARTNER → PARTNER_COLLECTS,
                     -- không phải thu). Không loại thì mọi lượt có HPV/xét nghiệm
                     -- ngoài là "còn nợ" suốt 30 ngày: staging 29/10 kéo 567 lượt,
                     -- 2 MB, 5s mỗi lần tải bảng — trong khi chỉ 15 lượt chờ thu.
                     AND NOT (
                       NOT EXISTS(SELECT 1 FROM public.lieu_trinh_buoi lb
                                   WHERE lb.clinic_id=so.clinic_id
                                     AND lb.service_order_id=so.id
                                     AND lb.go_luc IS NULL)
                       AND EXISTS(SELECT 1 FROM public.service_price pr
                                   WHERE pr.clinic_id=so.clinic_id
                                     AND pr.service_code=so.service_code
                                     AND pr.active AND pr."group"='dich_vu')
                       AND NOT EXISTS(SELECT 1 FROM public.service_price pr
                                   WHERE pr.clinic_id=so.clinic_id
                                     AND pr.service_code=so.service_code
                                     AND pr.active AND pr."group"='dich_vu'
                                     AND pr.billing_owner IS DISTINCT FROM
                                         'EXTERNAL_PARTNER')))"""
_CU_DON_THUOC = """EXISTS(SELECT 1 FROM public.prescription rx
                   WHERE rx.clinic_id=old.clinic_id AND rx.visit_id=old.visit_id
                     AND rx.removed_at IS NULL
                     AND NOT EXISTS(SELECT 1 FROM public.payment_cycle pc
                       WHERE pc.clinic_id=old.clinic_id AND pc.visit_id=old.visit_id
                         AND pc.kind='thuoc'
                         AND pc.status IN ('PAID','PENDING_VERIFICATION')))"""
#: Lượt cũ CÓ THỂ còn nợ PHÍ KHÁM: phí khám mặc định tự tính (không cần tick),
#: nên lượt chưa có lần thu dịch vụ nào là còn khoản. Trước đây những lượt này
#: chỉ lọt vào bảng nhờ vế đơn thuốc — quầy dịch vụ bỏ vế đơn thuốc ($6) thì
#: phải giữ chúng bằng vế này (staging 29/10: 2 khách đang chờ thu phí khám).
_CU_CO_THE_NO_KHAM = """(NOT EXISTS(SELECT 1 FROM public.payment_cycle pc
                   WHERE pc.clinic_id=old.clinic_id AND pc.visit_id=old.visit_id
                     AND pc.kind='dich_vu'
                     AND pc.status IN ('PAID','PENDING_VERIFICATION'))
                 OR EXISTS(SELECT 1 FROM public.luot_phi_kham l
                   WHERE l.clinic_id=old.clinic_id AND l.visit_id=old.visit_id
                     AND l.bo_luc IS NULL
                     AND l.chon_luc > (SELECT max(pc.created_at)
                       FROM public.payment_cycle pc
                      WHERE pc.clinic_id=old.clinic_id AND pc.visit_id=old.visit_id
                        AND pc.kind='dich_vu'
                        AND pc.status IN ('PAID','PENDING_VERIFICATION'))))"""
_CU_CK_CHUA_VE = """EXISTS(SELECT 1 FROM public.payment_cycle pc
                   WHERE pc.clinic_id=old.clinic_id AND pc.visit_id=old.visit_id
                     AND pc.status='PENDING_VERIFICATION')"""


def _chua_ngung(visit: str) -> str:
    """Điều kiện SQL cho vế "lượt CŨ còn việc tồn": không chọn cơ sở ($5 NULL) thì
    bỏ lượt của cơ sở đã NGỪNG hoạt động (Tuyền 14/10/2026) — chỉ ẩn khỏi hàng chờ,
    nợ / tiền thừa vẫn nằm trong sổ; chọn đúng cơ sở ngừng ($5) thì vẫn thấy."""
    return (
        "($5::uuid IS NOT NULL OR NOT "
        + sql_cua_co_so_ngung("$1", f"public.co_so_cua_luot($1::uuid, {visit})")
        + ")"
    )


# Một câu, một vòng mạng. Sáu tập dữ liệu gói trong một JSON.
_SQL = (
    """
WITH v AS (
    SELECT vi.visit_id,
           vi.clinic_patient_id,
           vi.appointment_id,
           p.full_name,
           p.patient_code,
           p.phone_primary,
           a.status                AS appt_status,
           a.so_booking,
           a.so_tiep_don,
           st.name                 AS exam_service_name,
           bs.full_name            AS bac_si,
           -- Đã về: check-out (`closed_at`) hoặc lượt đã đóng — FINALIZED,
           -- AMENDED, INCOMPLETE (về giữa chừng) đều không tick lại ở quầy.
           (vi.closed_at IS NOT NULL
            OR vi.status IN ('FINALIZED', 'AMENDED', 'INCOMPLETE')) AS da_ve,
           -- CHỜ Ở QUẦY TỪ LÚC NÀO (27/09/2026): chỉ định còn nợ sớm nhất (lúc
           -- bác sĩ chỉ định); không có chỉ định thì lúc khám xong, rồi check-in.
           coalesce(
               (SELECT min(coalesce(so.authorized_at, so.created_at))
                  FROM public.service_order so
                 WHERE so.clinic_id = vi.clinic_id AND so.visit_id = vi.visit_id
                   AND so.selection_status IN ('PENDING', 'SELECTED')
                   -- V10 làm trước, thu sau: đã xếp / đang làm / làm xong mà
                   -- chưa thu vẫn là khoản chờ ở quầy.
                   AND so.exec_status IN
                       ('authorized', 'assigned', 'in_progress', 'performed')
                   AND coalesce(so.execution_status, 'PENDING')
                       IN ('PENDING', 'IN_PROGRESS', 'COMPLETED')
                   AND NOT EXISTS (
                       SELECT 1 FROM public.payment_bill_line bl
                         JOIN public.payment_cycle c
                           ON c.clinic_id = bl.clinic_id
                          AND c.payment_cycle_id = bl.payment_cycle_id
                        WHERE bl.clinic_id = so.clinic_id
                          AND bl.source_type = 'service_order'
                          AND bl.source_id = so.id::text
                          AND c.status IN ('PENDING_VERIFICATION', 'PAID'))),
               vi.exam_completed_at, vi.checked_in_at, vi.created_at) AS cho_tu,
           """
    + kham_xong_sql("vi")
    + """                    AS kham_xong
      FROM public.visit vi
      LEFT JOIN public.staff bs ON bs.id = vi.attending_doctor_id
      LEFT JOIN public.appointment a
             ON a.id = vi.appointment_id AND a.clinic_id = vi.clinic_id
      LEFT JOIN public.patient p
             ON p.clinic_patient_id = vi.clinic_patient_id
            AND p.clinic_id = vi.clinic_id
      LEFT JOIN public.service_type st
             ON st.id = coalesce(vi.service_type_id, a.service_type_id)
     WHERE vi.clinic_id = $1::uuid
       -- TẬP ỨNG VIÊN = lượt trong ngày ∪ lượt còn nợ, mỗi vế đi chỉ mục của
       -- nó. Viết `ngày OR EXISTS(nợ)` thẳng trong WHERE thì Postgres không
       -- dùng được chỉ mục created_at: quét mọi lượt từng có (chậm dần theo
       -- tháng) và ước chi phí ~1 triệu — đủ bật JIT, 3s mỗi lần tải (09/10/2026).
       AND vi.visit_id IN (
            SELECT d.visit_id FROM public.visit d
             WHERE NOT $7::boolean AND d.clinic_id = $1::uuid
               AND d.created_at >= $2 AND d.created_at < $3
            UNION ALL
            -- QUẦY THUỐC THEO NGÀY ($7, Tuyền 16/11/2026): chỉ lượt của đúng
            -- ngày đang xem — ngày check-in (không có thì ngày tạo lượt: lượt
            -- bán lẻ / nhập tay chưa check-in). Không kéo lượt ngày khác; nơi
            -- gọi tắt mọi vế "cũ" ($4) và trả `ngay_khac_con_cho` để nhảy ngày.
            SELECT d.visit_id FROM public.visit d
             WHERE $7::boolean AND d.clinic_id = $1::uuid
               AND coalesce(d.checked_in_at, d.created_at) >= $2
               AND coalesce(d.checked_in_at, d.created_at) < $3
            UNION ALL
            -- THU NỢ (01/10/2026): lượt ngày trước đã GHI NỢ, còn chưa thu —
            -- khách quay lại trả ở quầy theo đúng đường thu có sẵn. Chỉ khi
            -- xem HÔM NAY ($4): xem lại một ngày cũ thì chỉ khách của ngày ấy.
            SELECT n.visit_id FROM public.cong_no n
             WHERE $4::boolean AND n.clinic_id = $1::uuid
               AND n.trang_thai = 'CHUA_THU'
               AND """
    + _chua_ngung("n.visit_id")
    + """
            UNION ALL
            -- VIỆC TỒN CỦA MỌI NGÀY (G4a nối màn, 14/10/2026): nút "Xử lý" ở
            -- /hoa-don mở đúng khách tại đây, nên mọi khoản việc tồn phải có chỗ
            -- xử lý, không bị cắt bởi hạn ngày của vế "đã về" bên dưới:
            --  · chuyển khoản CHỜ xác minh bất kể tuổi lượt ("Đã nhận tiền");
            --  · tiền phòng khám còn nợ khách (sổ nợ, chiều PHAI_TRA còn số dư)
            --    — khối "Tiền thừa" có nút hoàn.
            SELECT pc.visit_id FROM public.payment_cycle pc
             WHERE $4::boolean AND pc.clinic_id = $1::uuid
               AND pc.status = 'PENDING_VERIFICATION'
               AND """
    + _chua_ngung("pc.visit_id")
    + """
            UNION ALL
            SELECT n.visit_id FROM public.so_no n
             WHERE $4::boolean AND n.clinic_id = $1::uuid
               AND n.chieu = 'PHAI_TRA' AND n.so_du > 0
               AND """
    + _chua_ngung("n.visit_id")
    + """
               AND NOT EXISTS (SELECT 1 FROM public.so_no m
                                WHERE m.clinic_id = n.clinic_id
                                  AND m.visit_id = n.visit_id
                                  AND m.chieu = n.chieu AND m.seq > n.seq)
            UNION ALL
            SELECT old.visit_id FROM public.visit old
             WHERE $4::boolean AND old.clinic_id=$1::uuid AND old.created_at<$2
               AND """
    + _chua_ngung("old.visit_id")
    + """
               AND NOT """
    + _LUOT_CU_DA_VE
    + """
               AND ("""
    + _CU_CHI_DINH
    + """ OR (($6::boolean OR """
    + _CU_CO_THE_NO_KHAM
    + """) AND """
    + _CU_DON_THUOC
    + """)
                 OR """
    + _CU_CK_CHUA_VE
    + """)
            UNION ALL
            (SELECT old.visit_id FROM public.visit old
              WHERE $4::boolean AND old.clinic_id=$1::uuid AND old.created_at<$2
                AND """
    + _chua_ngung("old.visit_id")
    + """
                AND old.created_at >= $2 - interval '"""
    + str(CU_DA_VE_SO_NGAY)
    + """ days'
                AND """
    + _LUOT_CU_DA_VE
    + """
                AND ("""
    + _CU_CHI_DINH
    + """ OR """
    + _CU_CK_CHUA_VE
    + """
                 OR (($6::boolean OR """
    + _CU_CO_THE_NO_KHAM
    + """) AND """
    + _CU_DON_THUOC
    + """
                     AND old.created_at >= $2
                         - interval '"""
    + str(CU_DON_THUOC_SO_NGAY)
    + """ days'))
              ORDER BY old.created_at DESC LIMIT """
    + str(CU_DA_VE_TRAN)
    + """))
       -- CƠ SỞ ĐANG ĐỨNG ($5, 08/10/2026): chỉ khách của cơ sở ấy. Lượt chưa
       -- biết cơ sở vẫn hiện; $5 NULL (danh tính không mang cơ sở) = không lọc.
       AND coalesce(vi.location_id, a.location_id, $5::uuid)
           IS NOT DISTINCT FROM coalesce($5::uuid, vi.location_id, a.location_id)
       -- Luật 1: đã khám xong (ô thuốc + dịch vụ), HOẶC đã có chỉ định chính
       -- thức (ô dịch vụ — trả tiền trong lúc phiên bác sĩ còn mở).
       AND ("""
    + kham_xong_sql("vi")
    + """
            OR EXISTS (
                SELECT 1 FROM public.service_order so
                 WHERE so.clinic_id = vi.clinic_id AND so.visit_id = vi.visit_id
                   AND so.selection_status IS NOT NULL
                   AND so.exec_status NOT IN ('draft', 'cancelled'))
            -- Ô THUỐC: đã có đơn (nhóm 4, 24/09 — không đợi khám xong).
            OR EXISTS (
                SELECT 1 FROM public.prescription rx
                 WHERE rx.clinic_id = vi.clinic_id AND rx.visit_id = vi.visit_id
                   AND rx.removed_at IS NULL)
            -- TIỀN THỪA (hoàn tác 01/10/2026): đã thu cho chỉ định nay đã bỏ /
            -- không làm — lượt vẫn ở quầy để hoàn hoặc trừ vào dịch vụ khác.
            OR EXISTS (
                SELECT 1 FROM public.service_order so
                  JOIN public.payment_bill_line bl
                    ON bl.clinic_id = so.clinic_id
                   AND bl.source_type = 'service_order'
                   AND bl.source_id = so.id::text
                  JOIN public.payment_cycle pc
                    ON pc.clinic_id = bl.clinic_id
                   AND pc.payment_cycle_id = bl.payment_cycle_id
                 WHERE so.clinic_id = vi.clinic_id AND so.visit_id = vi.visit_id
                   AND so.exec_status IN ('cancelled', 'not_performed')
                   AND pc.status = 'PAID')
            -- TRẢ TRƯỚC LIỆU TRÌNH chưa thu (08/10/2026): lượt chỉ có dòng
            -- "trả trước k buổi" (vd buổi hôm nay đã phủ 0đ, khách trả thêm)
            -- vẫn là khoản chờ ở quầy dịch vụ.
            OR EXISTS (
                SELECT 1 FROM public.lieu_trinh_tra_truoc t
                 WHERE t.clinic_id = vi.clinic_id AND t.visit_id = vi.visit_id
                   AND t.bo_luc IS NULL
                   AND NOT EXISTS (
                       SELECT 1 FROM public.payment_bill_line bl
                         JOIN public.payment_cycle c
                           ON c.clinic_id = bl.clinic_id
                          AND c.payment_cycle_id = bl.payment_cycle_id
                        WHERE bl.clinic_id = t.clinic_id
                          AND bl.source_type = 'lieu_trinh'
                          AND bl.source_id = t.id::text
                          AND c.status = 'PAID')))
     ORDER BY vi.created_at DESC
     -- Không cắt ứng viên trước khi dựng hoá đơn: lượt mới đã thu có thể
     -- đẩy khách cũ chưa trả ra khỏi quầy. Tập đã giới hạn theo ngày đang
     -- xem và các khoản tồn chưa xử lý; không lấy toàn bộ lịch sử đã thu.
),
-- Giá MỘT lần mỗi mã dịch vụ (bảng giá không có chỉ mục theo mã): tra từng chỉ
-- định là quét cả bảng giá ~1.400 lần mỗi lần tải quầy (03/11/2026). Cùng thứ
-- tự ưu tiên nhóm "dich_vu"; `id` chỉ để hoà không đổi giữa các lần chạy.
gia AS MATERIALIZED (
    SELECT DISTINCT ON (pr.service_code) pr.service_code, pr.unit_price
      FROM public.service_price pr
     WHERE pr.clinic_id = $1::uuid AND pr.active
     ORDER BY pr.service_code, (pr."group" = 'dich_vu') DESC, pr.id
)
SELECT json_build_object(
  'visits', (SELECT coalesce(json_agg(row_to_json(v)), '[]'::json) FROM v),
  -- MỘT NGUỒN CHỈ ĐỊNH (Tuyền 16/09/2026): `service_order`. Trước đây hoá đơn
  -- ghép từ bảng kết quả xét nghiệm + nhật ký dịch vụ — hai đường cũ; đo trên
  -- final cloud nhật ký dịch vụ có 0 dòng trong khi 8 chỉ định thật nằm ở đây,
  -- tức thu ngân sẽ thu THIẾU mọi dịch vụ bác sĩ chỉ định.
  --
  -- Giá tra theo MÃ dịch vụ, không theo tên: chỉ định mang sẵn service_code.
  -- Nháp, đã huỷ, không làm được → không tính tiền.
  'orders', (
     SELECT coalesce(json_agg(json_build_object(
              'id', o.id, 'visit_id', o.visit_id, 'name', o.service_name,
              'service_code', o.service_code, 'exec_status', o.exec_status,
              'unit_price', gia.unit_price)
              ORDER BY o.created_at, o.id), '[]'::json)
       FROM public.service_order o
       LEFT JOIN gia ON gia.service_code = o.service_code
      WHERE o.clinic_id = $1::uuid
        AND o.visit_id IN (SELECT visit_id FROM v)
        AND o.exec_status NOT IN ('draft', 'cancelled', 'not_performed')),
  'drugs', (
     SELECT coalesce(json_agg(json_build_object(
              'id', d.id, 'visit_id', d.visit_id, 'name', d.drug_name_raw,
              'quantity', d.quantity, 'dosage', d.dosage_instructions)),
            '[]'::json)
       FROM public.prescription d
      WHERE d.visit_id IN (SELECT visit_id FROM v)  -- "khách không lấy" / Huỷ đơn
        AND d.removed_at IS NULL AND d.refusal_reason IS NULL),  -- rời hàng chờ
  'prices', (
     SELECT coalesce(json_agg(json_build_object(
              'name', pr.name, 'group', pr."group",
              'unit_price', pr.unit_price)), '[]'::json)
       FROM public.service_price pr
      WHERE pr.clinic_id = $1::uuid AND pr.active AND pr.unit_price IS NOT NULL),
  'paid', (
     SELECT coalesce(json_agg(json_build_object(
              'visit_id', pay.visit_id, 'kind', pay.kind)), '[]'::json)
       FROM public.payment pay
      WHERE pay.visit_id IN (SELECT visit_id FROM v)
        AND pay.status = 'PAID'
        -- Phiếu thu đã HUỶ không còn là đã thu. Hôm nay chưa có dòng nào bị
        -- huỷ nên bỏ sót cũng chưa lộ ra — đúng loại lỗi chỉ hiện hình vào
        -- ngày đầu tiên có người huỷ một phiếu thu.
        AND pay.voided_at IS NULL)
) AS data
"""
)


async def quyen_thu_theo_loai(
    conn: asyncpg.Connection, identity: StaffIdentity
) -> dict[str, bool]:
    """UI hints use the current roster too; writes recheck the target visit."""
    from typing import cast

    from clinicai.core.exceptions import SafetyGateError
    from clinicai.services.cashier_scope_service import CashierScopeService

    result = {}
    for kind, permission in [
        ("dich_vu", "payment.service.collect"),
        ("thuoc", "payment.medicine.collect"),
    ]:
        try:
            scope = await CashierScopeService(
                cast(asyncpg.Pool, conn)
            ).authorize_active(
                identity,
                kind=kind,
            )
            result[kind] = scope.actor_id is None or await can(
                conn, identity, permission
            )
        except SafetyGateError:
            result[kind] = False
    return result


def hoan_tac_cua(
    status: object,
    kind: object,
    hoan: dict[str, Any] | None,
    quyen: dict[str, bool],
) -> dict[str, Any]:
    """Nút "Hoàn tác lần thu" của một dòng giao dịch: có hiện không + vì sao. Thuần."""
    from clinicai.services.payment_service import ly_do_khong_hoan_tac

    co_hoan = any(
        k.get("status") in ("PENDING", "COMPLETED")
        for k in ((hoan or {}).get("khoan_hoan") or [])
    )
    ly = ly_do_khong_hoan_tac(status, kind, co_hoan)
    if ly is None and not quyen.get(str(kind), False):
        ly = "Bạn không có quyền thu loại tiền này."
    return {"duoc": ly is None, "ly_do_khong": ly}


class CashierBoardService:
    async def giao_dich(
        self,
        *,
        identity: StaffIdentity,
        tu: Any,
        den: Any,
        kind: Any = None,
        scope_starts: list[datetime] | None = None,
        scope_ends: list[datetime] | None = None,
        scope_actor: str | None = None,
    ) -> dict[str, Any]:
        """Giao dịch đã ghi trong khoảng ngày — CHỈ ĐỌC, kể cả dòng đã huỷ.

        Batch pilot 18/09: "đã thanh toán hôm nay" và "lịch sử giao dịch". Không
        ghi đè lịch sử: dòng huỷ vẫn hiện, kèm ai huỷ, lúc nào, vì sao. Phương
        thức thanh toán CHƯA có cột trong `payment` — trả null, không đoán.
        """
        # ``kind`` (01/10/2026): thuốc và dịch vụ thu RIÊNG HẲN — mỗi quầy chỉ xem
        # sổ của loại tiền mình; bỏ trống (hoặc rác) = cả hai, cho script / tích
        # hợp cũ. Tab của hai quầy luôn gửi ``kind``.
        loai = [kind] if kind in ("dich_vu", "thuoc") else ["dich_vu", "thuoc"]
        a, b = doc_khoang_ngay(tu, den)
        # SỔ CÁC LẦN THU (contract tiền–thuốc CP2): một dòng mỗi lần thu, kể cả
        # lần đã huỷ và lần chuyển khoản chờ xác minh/đã huỷ chờ. Bản trước đọc
        # `payment` — dòng hiện tại, bị tái dùng sau khi huỷ → mất lần thu cũ.
        rows = await self._pool.fetch(
            """
            SELECT pc.payment_cycle_id::text AS id, pc.visit_id::text AS visit_id,
                   pc.kind, pc.status, pc.amount,
                   -- Hình thức / mã GD HIỆU LỰC (sau mọi lần đổi — V7).
                   hinh_thuc_hieu_luc(pc.clinic_id, pc.payment_cycle_id,
                                      pc.method) AS method,
                   ma_gd_hieu_luc(pc.clinic_id, pc.payment_cycle_id,
                                  pc.reference) AS reference,
                   -- Chia theo hình thức (TM + CK) HIỆU LỰC — 01/10/2026.
                   phan_thu_hieu_luc(pc.clinic_id, pc.payment_cycle_id,
                                     pc.method, pc.amount) AS phan,
                   pc.legacy, pc.can_doi_soat, pc.created_at, pc.paid_at,
                   pc.closed_at,
                   pc.close_reason,
                   p.full_name, p.patient_code, p.phone_primary,
                   cb.full_name AS nguoi_tao,
                   xn.full_name AS nguoi_xac_nhan,
                   dg.full_name AS nguoi_huy,
                   (vi.closed_at IS NOT NULL AND pc.closed_at IS NOT NULL
                    AND pc.closed_at > vi.closed_at) AS sau_khi_dong_luot
              FROM payment_cycle pc
              JOIN visit vi
                ON vi.visit_id = pc.visit_id AND vi.clinic_id = pc.clinic_id
              LEFT JOIN appointment ap
                ON ap.id = vi.appointment_id AND ap.clinic_id = vi.clinic_id
              LEFT JOIN patient p
                ON p.clinic_patient_id = vi.clinic_patient_id
               AND p.clinic_id = vi.clinic_id
              LEFT JOIN staff cb ON cb.id = pc.created_by
              LEFT JOIN staff xn ON xn.id = pc.confirmed_by
              LEFT JOIN staff dg ON dg.id = pc.closed_by
             WHERE pc.clinic_id = $1::uuid AND pc.kind = ANY($4::text[])
               AND ($8::uuid IS NULL OR pc.created_by=$8::uuid
                    OR pc.confirmed_by=$8::uuid)
               AND ($6::timestamptz[] IS NULL OR EXISTS(
                    SELECT 1 FROM unnest($6::timestamptz[], $7::timestamptz[])
                    AS allowed(start_at,end_at)
                    WHERE (CASE WHEN pc.created_by=$8::uuid THEN pc.created_at
                      ELSE coalesce(pc.paid_at,pc.created_at) END)>=allowed.start_at
                      AND (CASE WHEN pc.created_by=$8::uuid THEN pc.created_at
                      ELSE coalesce(pc.paid_at,pc.created_at) END)<allowed.end_at))
               AND ((CASE WHEN pc.created_by=$8::uuid THEN pc.created_at
                    ELSE coalesce(pc.paid_at,pc.created_at) END) AT TIME ZONE
                    'Asia/Ho_Chi_Minh')::date BETWEEN $2 AND $3
               -- Chỉ giao dịch của cơ sở đang đứng ($5 NULL = không lọc).
               AND coalesce(vi.location_id, ap.location_id, $5::uuid)
                   IS NOT DISTINCT FROM
                   coalesce($5::uuid, vi.location_id, ap.location_id)
             ORDER BY coalesce(pc.paid_at, pc.created_at) DESC
             LIMIT 1000
            """,
            identity.clinic_id,
            a,
            b,
            loai,
            identity.location_id or None,
            scope_starts,
            scope_ends,
            scope_actor,
        )
        # CP5: khoản hoàn của từng lần thu đã từng thu (kể cả đã huỷ phiếu) +
        # dòng còn hoàn được. Nút hoàn chỉ cho vai hoàn tiền TẠM THỜI (HOLD J4).
        async with self._pool.acquire() as conn:
            hoan = await hoan_cua_cac_lan_thu(
                conn, identity, [r["id"] for r in rows if r["paid_at"] is not None]
            )
            doi = await trang_thai_doi(
                conn, identity.clinic_id, [r["id"] for r in rows if r["paid_at"]]
            )
            anh = await anh_cua_cac_lan_thu(
                conn, identity.clinic_id, [r["id"] for r in rows]
            )
            quyen = await quyen_thu_theo_loai(conn, identity)
            # Hoàn tiền theo lego thu (Tuyền 06/10/2026, thay HOLD J4 chỉ Quản lý).
            co_hoan = any(quyen[k] for k in loai)
        return {
            "tu": a.isoformat(),
            "den": b.isoformat(),
            "co_quyen_hoan": co_hoan,
            "giao_dich": [
                {
                    "id": r["id"],
                    "visit_id": r["visit_id"],
                    "ten": r["full_name"],
                    "ma_bn": r["patient_code"],
                    "sdt": r.get("phone_primary"),
                    "loai": r["kind"],
                    "trang_thai": r["status"],
                    "so_tien": float(r["amount"]) if r["amount"] is not None else None,
                    "luc": (r["paid_at"] or r["created_at"]).isoformat(),
                    "tao_luc": r["created_at"].isoformat(),
                    "nguoi_thu": r["nguoi_xac_nhan"] or r["nguoi_tao"],
                    # NULL = phiếu thu trước CP2 — không biết phương thức, không đoán.
                    "phuong_thuc": r["method"],
                    "ma_giao_dich": r["reference"],
                    "legacy": r["legacy"],
                    "can_doi_soat": r["can_doi_soat"],
                    "huy_luc": r["closed_at"].isoformat() if r["closed_at"] else None,
                    "nguoi_huy": r["nguoi_huy"],
                    "ly_do_huy": r["close_reason"],
                    "sau_khi_dong_luot": r["sau_khi_dong_luot"],
                    "hoan": visible_refunds(
                        hoan.get(r["id"]),
                        None if scope_actor else scope_starts,
                        None if scope_actor else scope_ends,
                    ),
                    # [Đổi hình thức] (V7): cờ đổi được + lịch sử đổi.
                    "doi_hinh_thuc": doi.get(r["id"]),
                    # Chia hình thức + ảnh chuyển khoản + nút Hoàn tác (01/10).
                    "phan": doc_phan_db(r["phan"]),
                    "anh_ck": anh.get(r["id"], []),
                    "hoan_tac": hoan_tac_cua(
                        r["status"], r["kind"], hoan.get(r["id"]), quyen
                    ),
                }
                for r in rows
            ],
        }

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def board(
        self,
        *,
        identity: StaffIdentity,
        modes: list[str],
        ngay: Any = None,
        scope_starts: list[datetime] | None = None,
        scope_ends: list[datetime] | None = None,
        scope_actor: str | None = None,
    ) -> dict[str, Any]:
        """Bảng thu của MỘT ngày (`ngay` YYYY-MM-DD giờ VN; rác / rỗng = hôm nay).

        Thanh ngày (02/10/2026): thu ngân xem lại ngày cũ để đối soát — khách
        chưa trả của ngày ấy vẫn thu được (không khoá). Máy chủ quyết khoảng.
        """
        want_svc = "dich_vu" in modes
        want_rx = "thuoc" in modes
        ngay_xem, start, end = khoang_ngay_xem(ngay)
        la_hom_nay = ngay_xem == hom_nay_vn()
        # QUẦY THUỐC THEO NGÀY (Tuyền 16/11/2026): "ngày thứ 7 14/11 thì còn
        # khách nào chờ thanh toán ngày đó thì … hiện ở ngày đó để xử lý đi, còn
        # hôm nay chưa có thì phải trống". Chỉ quầy CHỈ thuốc; quầy dịch vụ / gộp
        # giữ luật cũ (gom nợ, CK chờ, lượt cũ khi xem hôm nay).
        theo_ngay = want_rx and not want_svc

        # JIT TẮT cho riêng câu này (29/10/2026): ước lượng chi phí ~4,6 triệu
        # (vế lượt cũ quét bảng visit) nên Postgres tự biên dịch — EXPLAIN
        # staging: biên dịch 5,3s, chạy thật 0,3s. Memory 09/10 đã ghi; nay chặn
        # ở code (SET LOCAL chỉ sống trong giao dịch chỉ đọc này).
        async with self._pool.acquire() as c, c.transaction(readonly=True):
            await c.execute("SET LOCAL jit = off")
            row = await c.fetchval(
                _SQL,
                identity.clinic_id,
                start,
                end,
                # Quầy thuốc theo ngày: không vế "cũ" nào (nợ, CK chờ, sổ nợ,
                # lượt ngày trước) — chúng hiện ở đúng ngày của lượt.
                la_hom_nay and not theo_ngay,
                identity.location_id or None,
                # Lượt cũ chỉ còn ĐƠN THUỐC chưa mua là việc của quầy thuốc —
                # quầy dịch vụ kéo chúng vào thì ~290 lượt thừa (staging 29/10).
                want_rx,
                theo_ngay,
            )
            ngay_khac = (
                await ngay_khac_con_cho_thuoc(
                    c, identity.clinic_id, ngay_xem, identity.location_id or None
                )
                if theo_ngay
                else None
            )
        raw = json.loads(row) if isinstance(row, str) else row
        if len(raw.get("visits") or []) > CU_TRAN_CANH_BAO:
            logger.warning("cashier_board_tap_ung_vien_lon", so_luot=len(raw["visits"]))

        out = build_rows(raw, want_svc=want_svc, want_rx=want_rx)
        out["ngay"] = ngay_xem.isoformat()
        out["hom_nay"] = hom_nay_vn().isoformat()
        if ngay_khac is not None:
            # Hợp đồng API: [{ngay, nhan, so}] — màn chỉ hiện + nhảy ngày.
            out["ngay_khac_con_cho"] = ngay_khac
        # THUỐC VÀ DỊCH VỤ THU RIÊNG HẲN (Tuyền 01/10/2026): quầy nào chỉ thấy
        # sổ của loại tiền ấy — "đã thu" và "chờ xác minh" của loại kia không
        # trả về; quầy thuốc chỉ liệt kê lượt có đơn thuốc.
        loai = [k for k, co in (("dich_vu", want_svc), ("thuoc", want_rx)) if co]
        out["paid"] = [p for p in out["paid"] if p["kind"] in loai]
        if not want_svc:
            out["items"] = [i for i in out["items"] if i["drugs"]]
        # HOÁ ĐƠN MÁY CHỦ (contract tiền–thuốc C3, 19/09/2026): tổng tiền và
        # dấu hoá đơn mà thu ngân thấy phải là đúng thứ `PaymentService` sẽ tính
        # lại lúc thu — màn không tự cộng nữa (trước: thuốc cộng đơn giá, quên
        # nhân số lượng). Chỉ tính cho khoản CHƯA thu.
        from clinicai.services.bill_service import hoa_don_con_no_lo
        from clinicai.services.quay_thu_service import PhongQuay
        from clinicai.services.service_routing_service import (
            KHOA_NOI_BO,
            da_tra_cho_vao_phong,
        )
        from clinicai.services.service_selection_service import cho_khach_quyet
        from clinicai.services.thuoc.hoa_don_thuoc import hoa_don_thuoc_lo

        da_thu = {(p["visit_id"], p["kind"]) for p in out["paid"]}
        cho_rows = await self._pool.fetch(
            """
            SELECT payment_cycle_id::text AS payment_cycle_id,
                   visit_id::text AS visit_id, kind, amount, method, created_at,
                   phan_thu_hieu_luc(clinic_id, payment_cycle_id, method, amount)
                       AS phan
              FROM payment_cycle
             WHERE clinic_id = $1::uuid AND status = 'PENDING_VERIFICATION'
               AND visit_id = ANY($2::uuid[]) AND kind = ANY($3::text[])
            """,
            identity.clinic_id,
            [i["visit_id"] for i in out["items"]],
            loai,
        )
        async with self._pool.acquire() as conn:
            anh_cho = await anh_cua_cac_lan_thu(
                conn, identity.clinic_id, [r["payment_cycle_id"] for r in cho_rows]
            )
        out["cho_xac_minh"] = [
            {
                "payment_cycle_id": r["payment_cycle_id"],
                "visit_id": r["visit_id"],
                "kind": r["kind"],
                "so_tien": int(r["amount"]),
                "phuong_thuc": r["method"],
                "luc": r["created_at"].isoformat(),
                # Chia TM + CK của lần chờ (01/10/2026) + ảnh chuyển khoản.
                "phan": doc_phan_db(r["phan"]),
                # Số sao kê phải thấy (G4d, R1) — ô "ngân hàng thật nhận" so với nó.
                "so_tien_chuyen_khoan": so_tien_chuyen_khoan(
                    doc_phan_db(r["phan"]), r["method"], int(r["amount"])
                ),
                "anh_ck": anh_cho.get(r["payment_cycle_id"], []),
            }
            for r in cho_rows
        ]
        cho = {(r["visit_id"], r["kind"]) for r in cho_rows}
        # Tiền dịch vụ thu được NHIỀU lần (Slice 3): bác sĩ chỉ định thêm sau
        # lần thu đầu thì còn khoản mới. "Đã thu" của ô dịch vụ = hoá đơn CÒN
        # NỢ rỗng, không phải "từng có một phiếu thu" — tính lại ở dưới.
        con_no_dv: set[str] = set()
        vids = [i["visit_id"] for i in out["items"]]
        # Tiền còn nợ của TỪNG chỉ định (từ hoá đơn quầy vừa dựng) — cho nhóm
        # "Làm trước – thu sau" (30/09/2026 tối), không tính giá lần hai.
        no_theo_chi_dinh: dict[str, dict[str, int | None]] = {}
        async with self._pool.acquire() as conn:
            chon: dict[str, dict[str, Any]] = {}
            phong: dict[str, list[dict[str, Any]]] = {}
            pq = PhongQuay(conn, identity.clinic_id)
            chot0 = (
                await doc_chot_0d(conn, identity.clinic_id, vids) if want_svc else {}
            )
            # Nhập trễ: cong_no_service → bill_service → module này (vòng nhập).
            from clinicai.services.cong_no_service import doc_no_dang_mo

            no_mo = await doc_no_dang_mo(conn, identity.clinic_id, vids)
            if want_svc:
                chon = await cho_khach_quyet(conn, identity.clinic_id, vids)
            if want_svc and not await pq.nhan_tai_phong():
                # Đã trả, chưa bắt đầu → xếp / đổi phòng SAU khi thu (24/09) —
                # chỉ khi dây Nhận tại phòng TẮT (bật: phòng tự Nhận ở Sắp đến).
                # CHỈ lượt của chính ngày đang xem ("hôm nào xong hôm đó",
                # 29/10/2026): chỉ định ngày cũ chưa làm nằm ở khung "chỉ định
                # cũ" bàn khám ([Làm hôm nay]) — ở quầy chúng là 78 dòng "chờ vào
                # phòng" của khách đã về, và mỗi dòng tốn một lần dò phòng.
                vids_trong_ngay = [
                    r["visit_id"]
                    for r in await conn.fetch(
                        "SELECT visit_id::text AS visit_id FROM public.visit"
                        " WHERE clinic_id = $1::uuid AND visit_id = ANY($2::uuid[])"
                        "   AND created_at >= $3 AND created_at < $4",
                        identity.clinic_id,
                        vids,
                        start,
                        end,
                    )
                ]
                phong = await da_tra_cho_vao_phong(
                    conn, identity.clinic_id, vids_trong_ngay
                )
            # HOÁ ĐƠN CỦA CẢ BẢNG theo lô (29/10/2026): trước đây tính từng lượt
            # (~10 câu SQL mỗi lượt × ~300 lượt = 3.953 câu, 11s, giữ một kết
            # nối suốt — vài tab quầy là hết pool). Cùng hàm, cùng luật — chỉ đọc
            # cho cả danh sách một lần.
            can_dv = [
                i["visit_id"]
                for i in out["items"]
                if want_svc and (i["visit_id"], "dich_vu") not in cho
            ]
            can_thuoc = [
                i["visit_id"]
                for i in out["items"]
                if want_rx
                and (i["visit_id"], "thuoc") not in cho
                and (i["visit_id"], "thuoc") not in da_thu
            ]
            hd_dv = await hoa_don_con_no_lo(
                conn, clinic_id=identity.clinic_id, visit_ids=can_dv
            )
            hd_thuoc = await hoa_don_thuoc_lo(
                conn, clinic_id=identity.clinic_id, visit_ids=can_thuoc
            )
            # Hoá đơn DỰ KIẾN của quầy (chỉ định chờ khách quyết tính như chọn).
            cho_quyet = {v: ids for v in can_dv if (ids := _cho_quyet(chon.get(v)))}
            hd_quay = (
                await hoa_don_con_no_lo(
                    conn,
                    clinic_id=identity.clinic_id,
                    visit_ids=list(cho_quyet),
                    coi_nhu_chon=cho_quyet,
                )
                if cho_quyet
                else {}
            )
            for item in out["items"]:
                hd: dict[str, Any] = {}
                tinh_dv: HoaDon | None = None
                for k in loai:
                    if (item["visit_id"], k) in cho:
                        continue
                    if k == "thuoc" and (item["visit_id"], k) in da_thu:
                        continue
                    tinh = (hd_dv if k == "dich_vu" else hd_thuoc)[item["visit_id"]]
                    if k == "dich_vu":
                        tinh_dv = tinh
                        no_theo_chi_dinh[item["visit_id"]] = _no_theo_chi_dinh(tinh)
                    if k == "dich_vu" and not tinh.dong and not tinh.dong_doi_tac:
                        continue
                    # Chỉ còn dịch vụ ĐỐI TÁC TỰ THU (27/09/2026): hiện để lễ tân
                    # nói "khách trả trực tiếp cho đối tác", nhưng KHÔNG tính là
                    # còn nợ — lượt không kẹt ở quầy.
                    if k == "dich_vu" and tinh.dong:
                        # Hoá đơn 0đ quầy đã bấm chốt (đúng bản này) = xong tiền.
                        if da_chot_0d(tinh, chot0.get(item["visit_id"])):
                            item["da_chot_0d"] = True
                        else:
                            con_no_dv.add(item["visit_id"])
                    hd[k] = tinh.cho_api()
                item["hoa_don"] = hd
                if want_svc:
                    item["chon_dich_vu"] = chon.get(item["visit_id"])
                    # Ô phòng trên dòng (27/09/2026): phòng chọn được, vắng
                    # nhất lên đầu — cùng tập dây H4.
                    item["xep_phong"] = [
                        {
                            **{k: v for k, v in x.items() if k not in KHOA_NOI_BO},
                            "phong_chon_duoc": await pq.cua(
                                x.get("node_code"),
                                item["visit_id"],
                                x.get("service_code"),
                            ),
                        }
                        for x in phong.get(item["visit_id"], [])
                    ]
                    if (item["visit_id"], "dich_vu") not in cho:
                        item["quay_thu"] = _quay_thu(
                            hd_quay.get(item["visit_id"]) or tinh_dv,
                            chon.get(item["visit_id"]),
                        )
                        # Lượt đang GHI NỢ: màn hiện nhãn, thu ở đây là thu nợ.
                        item["quay_thu"]["dang_no"] = no_mo.get(item["visit_id"])
                        # Hoá đơn DỰ KIẾN còn dòng khách làm → CHƯA thu xong.
                        # Hoá đơn thật chỉ có chỉ định đã chốt; lượt Điều trị
                        # không phí khám, chỉ định còn chờ chọn → hoá đơn thật
                        # rỗng → màn ghi "Đã thu" dù còn tiền (staging 08/10).
                        # Cùng vế với `_xep_hang_cho_thu`.
                        if con_khoan_quay(item["quay_thu"], item.get("da_chot_0d")):
                            con_no_dv.add(item["visit_id"])
            await _lam_truoc_dich_vu(
                conn,
                identity,
                out,
                want_svc=want_svc,
                no_theo_chi_dinh=no_theo_chi_dinh,
            )
            # Tiền thừa (hoàn tác 01/10/2026): đã thu cho chỉ định nay đã bỏ /
            # không làm — quầy hoàn cho khách hoặc trừ vào dịch vụ khác.
            thua = await tien_thua_cua_luot(conn, identity.clinic_id, vids)
            # Chỉ định đã xoá (06/10/2026): vẫn hiện ở quầy dịch vụ — gạch
            # ngang, ai xoá, lúc nào, lần mấy — không biến mất im lặng.
            da_bo = (
                await da_bo_cua_cac_luot(conn, identity.clinic_id, vids)
                if want_svc
                else {}
            )
            # Công ty trong hồ sơ khách (16/10/2026): quầy hiện ô tick "xuất hoá
            # đơn về công ty" nếu khách có; tick theo LƯỢT thu, không theo hồ sơ.
            cong_ty = await cong_ty_cua_khach(
                conn,
                identity.clinic_id,
                [i.get("clinic_patient_id") for i in out["items"]],
            )
            for item in out["items"]:
                item["tien_thua"] = thua.get(item["visit_id"])
                item["cong_ty"] = cong_ty.get(str(item.get("clinic_patient_id")), [])
                if want_svc:
                    item["da_bo_chi_dinh"] = da_bo.get(item["visit_id"], [])
        if want_svc:
            _xep_hang_cho_thu(out, cho={v for v, k in cho if k == "dich_vu"})
            out["dem"] = {
                "cho_thu": len(out["ds_cho_thu"]),
                "da_thu_hom_nay": await _dem_da_thu_hom_nay(
                    self._pool,
                    identity.clinic_id,
                    ngay_xem,
                    identity.location_id or None,
                    scope_starts,
                    scope_ends,
                    scope_actor,
                ),
            }
            khac = [p for p in out["paid"] if p["kind"] != "dich_vu"]
            out["paid"] = khac + [
                {"visit_id": i["visit_id"], "kind": "dich_vu"}
                for i in out["items"]
                if i["visit_id"] not in con_no_dv
                and (i["visit_id"], "dich_vu") not in cho
            ]
        return out if want_rx else bo_luot_khong_hien(out)


def _no_theo_chi_dinh(hd: HoaDon) -> dict[str, int | None]:
    """Chỉ định → tiền còn nợ, từ các dòng thu của MỘT hoá đơn dịch vụ đã dựng."""
    return {
        d.source_id: (int(d.thanh_tien) if d.thanh_tien is not None else None)
        for d in hd.dong_thu
        if d.source_type == "service_order"
    }


async def _lam_truoc_dich_vu(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    out: dict[str, Any],
    *,
    want_svc: bool,
    no_theo_chi_dinh: dict[str, dict[str, int | None]],
) -> None:
    """Phần "thu trước, trừ khi tick" (30/09/2026 tối) — CHỈ của quầy DỊCH VỤ:

    ``lam_truoc`` — tick "Làm trước – thu sau" của lượt + cờ bấm được; lượt đã
    tick kèm từng dịch vụ (Đã làm xong / Đang làm / Chưa làm + còn nợ) và
    ``nhom`` = ``LAM_XONG_THU_TIEN`` khi mọi dịch vụ đã xong mà còn nợ — lượt
    ấy nổi lên ĐẦU danh sách ("Đã làm xong — thu tiền").

    01/10/2026 (Tuyền: "không cho node thuốc thu hộ tiền dịch vụ", thuốc và
    dịch vụ thu riêng hẳn): bản 30/09 cho MỌI QUẦY THU HẾT (``no_khac``: quầy
    thuốc thấy nợ dịch vụ + [Thu luôn], quầy dịch vụ thấy nợ thuốc) — đã BỎ.
    Quầy thuốc không còn thấy tiền dịch vụ (kể cả bảng "Làm trước – thu sau"),
    quầy dịch vụ không còn thấy tiền thuốc.
    """
    if not want_svc:
        for item in out["items"]:
            item["lam_truoc"] = None
        return
    from clinicai.services.lam_truoc_thu_sau import (
        dich_vu_lam_truoc,
        trang_thai_lam_truoc,
    )

    vids = [i["visit_id"] for i in out["items"]]
    lam_truoc = await trang_thai_lam_truoc(conn, identity, vids)
    da_tick = [v for v, t in lam_truoc.items() if t["lam_truoc_thu_sau"]]
    dich_vu = await dich_vu_lam_truoc(
        conn, identity.clinic_id, da_tick, no_theo_chi_dinh
    )
    for item in out["items"]:
        vid = item["visit_id"]
        no_dv = dict(no_theo_chi_dinh.get(vid) or {})
        lt = dict(lam_truoc.get(vid) or {})
        dv = dich_vu.get(vid)
        con_no = sum(x for x in no_dv.values() if x)
        if dv is not None:
            lt["dich_vu"] = [
                {**x, "con_no": no_dv.get(x["id"])} if x["con_no"] is None else x
                for x in dv["dich_vu"]
            ]
            lt["nhom"] = (
                "LAM_XONG_THU_TIEN"
                if dv["da_lam_xong_het"] and con_no > 0
                else "LAM_TRUOC"
            )
        item["lam_truoc"] = lt or None
    # Lượt đã làm xong hết (đã tick) mà còn nợ lên đầu — thứ tự còn lại giữ nguyên.
    out["items"].sort(
        key=lambda i: (i.get("lam_truoc") or {}).get("nhom") != "LAM_XONG_THU_TIEN"
    )


def _cho_quyet(chon: dict[str, Any] | None) -> list[str]:
    """Chỉ định còn chờ khách quyết của một lượt (ô chọn dịch vụ quầy). Thuần."""
    return [
        c["id"]
        for c in (chon or {}).get("chi_dinh", [])
        if c.get("selection_status") == "PENDING"
    ]


def _quay_thu(tinh: Any, chon: dict[str, Any] | None) -> dict[str, Any]:
    """Hoá đơn MỘT khách của quầy (27/09/2026): hoá đơn còn nợ DỰ KIẾN — chỉ
    định còn chờ khách quyết tính như khách làm (mặc định của quầy) — ghép với
    danh sách chỉ định chờ quyết. Lệnh thu gộp chốt đúng lựa chọn ấy rồi dựng
    lại hoá đơn thật: cùng dòng, cùng ``revision``.

    ``tinh`` = hoá đơn dự kiến (``hoa_don_con_no_lo`` với ``coi_nhu_chon``) khi
    còn chỉ định chờ quyết, không thì hoá đơn thật của lượt — bảng tính sẵn theo
    lô."""
    from clinicai.services.quay_thu_service import dung_hoa_don_quay

    return dung_hoa_don_quay(tinh.cho_api(), chon)


def con_khoan_quay(qt: dict[str, Any], da_chot_0d: Any = False) -> bool:
    """Hoá đơn quầy (`quay_thu`) còn khoản phải xử lý — CHƯA xong tiền. Thuần.

    Còn khi có dòng khách làm (tick) mà quầy chưa chốt 0đ đúng bản. Buổi liệu
    trình đã được tiền TRẢ TRƯỚC phủ (`lieu_trinh.tra_truoc`) KHÔNG tính: nó
    không vào hoá đơn, "chốt 0đ" cũng không ghi được (hoá đơn không dòng) —
    tính vào thì lượt kẹt mãi ở chờ thu (staging 09/10/2026).
    """
    return not da_chot_0d and any(
        r.get("chon") and not (r.get("lieu_trinh") or {}).get("tra_truoc")
        for r in qt.get("phong_kham", [])
    )


def _xep_hang_cho_thu(out: dict[str, Any], *, cho: set[str]) -> None:
    """Ai đang CHỜ THU ở quầy dịch vụ + thứ tự (chờ lâu nhất lên đầu) + phút chờ.

    Máy chủ quyết (trước đây TSX tự lọc): đang chờ xác minh chuyển khoản/QR;
    còn dòng phòng khám thu (kể cả dòng chưa thu được vì thiếu giá — cần người
    xử lý); hoặc còn chỉ định chờ khách quyết (kể cả chỉ dịch vụ đối tác).
    """
    from clinicai.services.luot_kham_rules import cho_thu_lau, phut_cho

    bay_gio = datetime.now(CLINIC_TZ)
    ds: list[dict[str, Any]] = []
    for item in out["items"]:
        qt = item.get("quay_thu") or {}
        cho_quyet = any(
            c.get("selection_status") == "PENDING"
            for c in (item.get("chon_dich_vu") or {}).get("chi_dinh", [])
        )
        dang_cho = (
            item["visit_id"] in cho
            or (con_khoan_quay(qt, item.get("da_chot_0d")))
            or cho_quyet
            # Còn tiền thừa phải hoàn / trừ (hoàn tác chỉ định đã thu).
            or bool(item.get("tien_thua"))
        )
        cho_tu = _doc_luc(item.pop("cho_tu", None))
        phut = phut_cho(cho_tu, bay_gio)
        item["cho_phut"] = phut
        item["cho_lau"] = cho_thu_lau(phut)
        item["cho_thu"] = dang_cho
        # KHÁCH BỎ HẾT, CHƯA VỀ (staging 08/10/2026): lượt Điều trị không có phí
        # khám → bỏ tick dịch vụ duy nhất là hoá đơn rỗng, lượt rời "chờ thu" và
        # quầy mất chỗ tick lại (thao tác không hoàn tác được). Cờ này đưa lượt
        # vào khối "Khách đã bỏ dịch vụ" — tick lại là lượt về hàng chờ.
        item["tick_lai"] = (
            not dang_cho
            and not item.get("da_ve")
            and any(
                r.get("loai") == "chi_dinh" and not r.get("chon") and r.get("sua_duoc")
                for r in qt.get("phong_kham", [])
            )
        )
        if dang_cho:
            ds.append({"visit_id": item["visit_id"], "cho_tu": cho_tu})
    ds.sort(key=lambda x: (x["cho_tu"] is None, x["cho_tu"] or bay_gio))
    out["ds_cho_thu"] = [x["visit_id"] for x in ds]


def _doc_luc(v: Any) -> datetime | None:
    """Mốc giờ trong JSON của Postgres (chuỗi ISO) → datetime; rác → None."""
    if isinstance(v, datetime):
        return v
    if not isinstance(v, str) or not v:
        return None
    try:
        return datetime.fromisoformat(v)
    except ValueError:
        return None


async def _dem_da_thu_hom_nay(
    pool: asyncpg.Pool,
    clinic_id: str,
    ngay: date,
    location_id: str | None,
    scope_starts: list[datetime] | None = None,
    scope_ends: list[datetime] | None = None,
    scope_actor: str | None = None,
) -> int:
    """Số khách ở tab "Đã thu ngày …" — cùng tập với sổ gom theo khách
    (``QuayThuService.lich_su`` đúng ngày ấy, cùng cơ sở): lần thu đã thu hoặc
    khoản hoàn. ``location_id`` None = không lọc cơ sở."""
    return int(
        await pool.fetchval(
            """
            SELECT count(DISTINCT x.visit_id) FROM (
                SELECT visit_id FROM payment_cycle
                 WHERE clinic_id = $1::uuid AND kind = 'dich_vu'
                   AND paid_at IS NOT NULL
                   AND ($6::uuid IS NULL OR created_by=$6::uuid
                        OR confirmed_by=$6::uuid)
                   AND ((CASE WHEN created_by=$6::uuid THEN created_at ELSE paid_at END)
                     AT TIME ZONE 'Asia/Ho_Chi_Minh')::date = $2::date
                   AND ($4::timestamptz[] IS NULL OR EXISTS(
                        SELECT 1 FROM unnest($4::timestamptz[],$5::timestamptz[])
                        AS allowed(start_at,end_at)
                        WHERE (CASE WHEN created_by=$6::uuid THEN created_at
                          ELSE paid_at END)
                          >=allowed.start_at
                          AND (CASE WHEN created_by=$6::uuid THEN created_at
                          ELSE paid_at END)<allowed.end_at))
                UNION ALL
                SELECT visit_id FROM payment_refund
                 WHERE clinic_id = $1::uuid AND kind = 'dich_vu'
                   AND ($6::uuid IS NULL OR created_by=$6::uuid
                     OR completed_by=$6::uuid OR EXISTS(
                     SELECT 1 FROM payment_cycle pc
                     WHERE pc.clinic_id=payment_refund.clinic_id
                       AND pc.payment_cycle_id=payment_refund.payment_cycle_id
                       AND (pc.created_by=$6::uuid OR pc.confirmed_by=$6::uuid)))
                   AND status IN ('PENDING', 'COMPLETED')
                   AND (created_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date
                       = $2::date
                   AND ($4::timestamptz[] IS NULL OR EXISTS(
                        SELECT 1 FROM unnest($4::timestamptz[],$5::timestamptz[])
                        AS allowed(start_at,end_at)
                        WHERE created_at>=allowed.start_at
                          AND created_at<allowed.end_at))) x
             WHERE coalesce(public.co_so_cua_luot($1::uuid, x.visit_id), $3::uuid)
                   IS NOT DISTINCT FROM
                   coalesce($3::uuid, public.co_so_cua_luot($1::uuid, x.visit_id))
            """,
            clinic_id,
            ngay,
            location_id,
            scope_starts,
            scope_ends,
            scope_actor,
        )
        or 0
    )


def doc_khoang_ngay(tu: Any, den: Any, *, mac_dinh_ngay: int = 0) -> tuple[date, date]:
    """Khoảng ngày xem giao dịch (giờ VN). Rác/rỗng → mặc định, không ném.

    Mặc định HÔM NAY; ``den`` trước ``tu`` thì đổi chỗ; tối đa 92 ngày.
    """
    hom_nay = datetime.now(CLINIC_TZ).date()

    def _d(v: Any) -> date | None:
        if not isinstance(v, str) or not v.strip():
            return None
        try:
            return date.fromisoformat(v.strip()[:10])
        except ValueError:
            return None

    a = _d(tu) or hom_nay - timedelta(days=mac_dinh_ngay)
    b = _d(den) or hom_nay
    if b < a:
        a, b = b, a
    if (b - a).days > 92:
        a = b - timedelta(days=92)
    return a, b


def build_rows(raw: dict[str, Any], *, want_svc: bool, want_rx: bool) -> dict[str, Any]:
    """Ghép sáu tập thành các dòng thu ngân đọc được. Thuần, nên kiểm được."""
    price_thuoc: dict[str, float] = {}
    price_dv: dict[str, float] = {}
    for p in raw.get("prices") or []:
        if p.get("unit_price") is None:
            continue
        target = price_thuoc if p.get("group") == "thuoc" else price_dv
        target[norm_name(p.get("name"))] = float(p["unit_price"])

    orders_by_visit: dict[str, list[dict[str, Any]]] = {}
    for o in raw.get("orders") or []:
        name = clean_name(o.get("name"))
        if not name:
            continue
        gia = o.get("unit_price")
        orders_by_visit.setdefault(o["visit_id"], []).append(
            {
                "id": o["id"],
                "name": name,
                "price": float(gia)
                if gia is not None
                else price_dv.get(norm_name(name)),
            }
        )

    rx_by_visit: dict[str, list[dict[str, Any]]] = {}
    for d in raw.get("drugs") or []:
        name = (d.get("name") or "").strip()
        if not name:
            continue
        rx_by_visit.setdefault(d["visit_id"], []).append(
            {
                "id": d["id"],
                "name": name,
                "quantity": d.get("quantity"),
                "dosage": d.get("dosage"),
                "price": price_thuoc.get(norm_name(name)),
            }
        )

    items: list[dict[str, Any]] = []
    for v in raw.get("visits") or []:
        services: list[dict[str, Any]] = []
        if want_svc:
            # Luật 3: tiền khám đứng đầu.
            exam = clean_name(v.get("exam_service_name"))
            if exam:
                services.append(
                    {
                        "id": f"exam-{v['visit_id']}",
                        "name": exam,
                        "price": price_dv.get(norm_name(exam)),
                    }
                )
            services.extend(orders_by_visit.get(v["visit_id"], []))

        items.append(
            {
                "visit_id": v["visit_id"],
                "clinic_patient_id": v["clinic_patient_id"],
                "full_name": v.get("full_name"),
                "patient_code": v.get("patient_code"),
                "phone": v.get("phone_primary"),
                "appt_status": v.get("appt_status"),
                # Số booking + số check-in đứng cạnh tên ở MỌI khâu (Tuyền 27/09).
                "so_booking": v.get("so_booking"),
                "so_tiep_don": v.get("so_tiep_don"),
                # Dòng phụ của quầy (27/09/2026): loại khám · bác sĩ · chờ N′.
                "loai_kham": clean_name(v.get("exam_service_name")) or None,
                "bac_si": v.get("bac_si"),
                "cho_tu": v.get("cho_tu"),
                "da_ve": bool(v.get("da_ve")),
                "services": services,
                # Tiền thuốc không đợi khám xong (nhóm 4, 24/09/2026).
                "drugs": rx_by_visit.get(v["visit_id"], []) if want_rx else [],
            }
        )

    paid = [
        {"visit_id": p["visit_id"], "kind": p["kind"]}
        for p in raw.get("paid") or []
        if p.get("kind") in ("thuoc", "dich_vu")
    ]
    return {"items": items, "paid": paid}


_THU_VN = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")

#: Ngày KHÁC (trong CU_DA_VE_SO_NGAY ngày tới hôm nay) còn khách chờ thu THUỐC:
#: lượt còn dòng đơn mở (chưa gỡ, chưa chốt / "khách không mua") mà chưa có
#: phiếu thu thuốc nào còn hiệu lực. Ngày của lượt = ngày check-in, không có thì
#: ngày tạo — cùng luật với vế "quầy thuốc theo ngày" của `_SQL`. $5 = cơ sở.
_NGAY_KHAC_CON_CHO_SQL = """
SELECT (coalesce(v.checked_in_at, v.created_at) AT TIME ZONE 'Asia/Ho_Chi_Minh')::date
           AS ngay,
       count(*)::int AS so
  FROM public.visit v
  LEFT JOIN public.appointment a
         ON a.id = v.appointment_id AND a.clinic_id = v.clinic_id
 WHERE v.clinic_id = $1::uuid
   AND coalesce(v.checked_in_at, v.created_at) >= $2
   AND coalesce(v.checked_in_at, v.created_at) < $3
   AND NOT (coalesce(v.checked_in_at, v.created_at) >= $4
            AND coalesce(v.checked_in_at, v.created_at) < $4 + interval '1 day')
   AND coalesce(v.location_id, a.location_id, $5::uuid)
       IS NOT DISTINCT FROM coalesce($5::uuid, v.location_id, a.location_id)
   AND EXISTS (SELECT 1 FROM public.prescription rx
                WHERE rx.clinic_id = v.clinic_id AND rx.visit_id = v.visit_id
                  AND rx.removed_at IS NULL AND rx.closed_at IS NULL)
   AND NOT EXISTS (SELECT 1 FROM public.payment pay
                    WHERE pay.visit_id = v.visit_id AND pay.kind = 'thuoc'
                      AND pay.status = 'PAID' AND pay.voided_at IS NULL)
 GROUP BY 1
 ORDER BY 1
"""


async def ngay_khac_con_cho_thuoc(
    conn: asyncpg.Connection, clinic_id: str, ngay_xem: date, co_so: str | None
) -> list[dict[str, Any]]:
    """[{ngay, nhan ("T7 14/11"), so}] — ngày khác ngày đang xem còn khách chờ
    thu thuốc, cũ trước. Để quầy thuốc (lọc theo ngày) không quên khách cuối
    tuần: màn hiện "Còn N khách chờ thu ở ngày khác: …" bấm để nhảy ngày."""
    hom_nay = hom_nay_vn()
    _, dau_hom_nay, cuoi_hom_nay = khoang_ngay_xem(hom_nay.isoformat())
    _, dau_xem, _ = khoang_ngay_xem(ngay_xem.isoformat())
    rows = await conn.fetch(
        _NGAY_KHAC_CON_CHO_SQL,
        clinic_id,
        dau_hom_nay - timedelta(days=CU_DA_VE_SO_NGAY),
        cuoi_hom_nay,
        dau_xem,
        co_so,
    )
    return [
        {
            "ngay": r["ngay"].isoformat(),
            "nhan": f"{_THU_VN[r['ngay'].weekday()]} {r['ngay']:%d/%m}",
            "so": r["so"],
        }
        for r in rows
    ]


def khoang_ngay_xem(ngay: Any) -> tuple[date, datetime, datetime]:
    """Ngày thu ngân đang xem → (ngày, nửa đêm đầu, nửa đêm sau), giờ VN có múi giờ.

    `ngay` YYYY-MM-DD; rác / rỗng / trước 2020 → HÔM NAY, KHÔNG ném (luật hàm
    nhận ngày từ người dùng). Thuần — test được không cần database.
    """
    ngay_xem = doc_ngay_xem(ngay) or hom_nay_vn()
    dau = datetime(ngay_xem.year, ngay_xem.month, ngay_xem.day, tzinfo=CLINIC_TZ)
    return ngay_xem, dau, dau + timedelta(days=1)
