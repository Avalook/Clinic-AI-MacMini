"""Payment service: authoritative record/void of visit payments (Phase 4, cluster #3).

Ported from the Next.js route ``src/dashboard/app/api/payment/route.ts`` so the payment
rule lives in the backend instead of the frontend. Rules preserved 1:1:

* Two payment kinds per visit — ``thuoc`` (pharmacy) + ``dich_vu`` (services),
  unique per ``(visit_id, kind)``. Recording is an upsert (status ``PAID``).
* TIỀN THUỐC chỉ thu được khi bác sĩ đã khám xong — ``visit.exam_completed_at``
  (legacy: appointment ``COMPLETED``), see ``moc_kham_xong`` → otherwise 409.
  TIỀN DỊCH VỤ thu được ngay khi có chỉ định (Tuyền 24/09/2026 — khách trả
  tiền rồi đi làm, phiên bác sĩ còn mở). Void is NOT gated.
* Role → kinds: CASHIER_THUOC ⟶ {thuoc}, CASHIER_DV ⟶ {dich_vu},
  CASHIER/MANAGEMENT ⟶ both. Coarse role gate is done at the router with
  ``require_role``; this finer kind↔role check lives here.

The acting staff is the *server-verified* identity (``StaffIdentity.staff_id``),
not a client-supplied cookie.
"""

from __future__ import annotations

import json
import math
import os
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import asyncpg
import structlog

from clinicai.api.exceptions import (
    BillChangedError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from clinicai.api.identity import ClinicRole, StaffIdentity
from clinicai.core.clock import now_vn
from clinicai.core.exceptions import SafetyGateError
from clinicai.events.catalogue import (
    LanThuDaHoanTac,
    ThuocBiBo,
    TienDichVuDaThu,
    TienThuocDaThu,
)
from clinicai.events.emit import emit_event, nguoi
from clinicai.permissions.can import can, doi_quyen
from clinicai.permissions.catalogue import tra_quyen
from clinicai.services import pos_outbox
from clinicai.services.ban_le_service import dong_luot_ban_le, mo_lai_luot_ban_le
from clinicai.services.bill_service import (
    HoaDon,
    ap_giam_gia,
    hoa_don_theo_anh_chup,
    phan_bo_giam,
    tinh_hoa_don,
)
from clinicai.services.chot_0d import ghi_chot_0d
from clinicai.services.hoan_tac_giao_service import dao_giao_khi_huy_phieu
from clinicai.services.lenh_kham_core import bien_nhan_doc, bien_nhan_ghi, khoa_luot
from clinicai.services.lieu_trinh_tien import (
    CAU_HUY_TRA_TRUOC_DA_DUNG,
    loi_tien_lieu_trinh,
)
from clinicai.services.moc_kham_xong import kham_xong_sql
from clinicai.services.payment_access_service import head_money_grant
from clinicai.services.phan_lo_service import (
    PhanLo,
    can_theo_hoa_don,
    dao_ban,
    gan_lan_thu,
    ghi_ban,
    go_va_giu_ke_hoach,
    khoa_ban_thuoc,
    van_de_phan_lo,
)
from clinicai.services.phan_thu import (
    CHUYEN_KHOAN,
    PhanThu,
    ap_phan,
    chuan_hinh_thuc,
    doc_phan,
    doc_phan_db,
    hinh_thuc_chinh,
    so_tien_chuyen_khoan,
    tai_khoan_chon,
)
from clinicai.services.service_selection_service import (
    QUYEN_CHON_DICH_VU,
    SelectionInput,
    ap_lua_chon,
    validate_input,
)
from clinicai.services.tai_khoan_nhan_service import chon_cho_lan_thu
from clinicai.services.thuoc.het_hang import khoa_lo_cua_luot
from clinicai.services.tu_giao_khi_thu import (
    KetQuaTuGiao,
    ghi_loi_tu_giao,
    tu_giao_khi_thu,
)
from clinicai.services.vat_tu_ban_service import dong_bo_ban_vat_tu

logger = structlog.get_logger()


def dung_kho_thuoc_khi_thanh_toan() -> bool:
    """Tạm thời Tuyền chốt 20/09/2026: thu tiền thuốc không chờ kho/phân lô.

    Giữ code kho phía sau để bật lại khi scope kho được chốt.
    """
    return os.getenv(
        "CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0"
    ).strip().lower() in {"1", "true", "yes", "on"}


PAYMENT_KINDS: frozenset[str] = frozenset({"thuoc", "dich_vu"})


class QuayKhongThuLoaiNayError(ConflictError):
    """Quầy thu này không thu loại tiền ấy (HTTP 409)."""

    error_code: str = "QUAY_KHAC_LOAI"


_TEN_QUAY = {"thuoc": "Thu tiền thuốc", "dich_vu": "Thu tiền dịch vụ"}


def kiem_quay(quay: object, kind: str) -> None:
    """TIỀN THUỐC VÀ TIỀN DỊCH VỤ THU RIÊNG HẲN (Tuyền 01/10/2026).

    ``quay`` = quầy màn đang đứng (``thuoc`` | ``dich_vu``). Quầy thuốc không thu
    hộ tiền dịch vụ, quầy dịch vụ không thu hộ tiền thuốc — đi nhầm quầy thì
    máy chủ từ chối, kèm câu chỉ đúng quầy. ``None`` = lệnh không đi qua quầy
    (script, tích hợp): chỉ còn cửa quyền theo loại tiền. Thuần.
    """
    if quay is None:
        return
    if quay not in PAYMENT_KINDS:
        raise ValidationError(f"Quầy thu không hợp lệ: {quay!r}")
    if quay != kind:
        raise QuayKhongThuLoaiNayError(
            f"Quầy “{_TEN_QUAY[str(quay)]}” không thu tiền "
            f"{'dịch vụ' if kind == 'dich_vu' else 'thuốc'} — "
            f"khoản này thu ở quầy “{_TEN_QUAY[kind]}”."
        )


# Contract tiền–thuốc A2/C6: tiền mặt = nhân viên xác nhận đã nhận đủ; chuyển
# khoản/QR chỉ PAID khi có người xác minh kèm mã giao dịch.
PAYMENT_METHODS: frozenset[str] = frozenset({"CASH", "TRANSFER", "QR"})
DIEN_TU: frozenset[str] = frozenset({"TRANSFER", "QR"})
CHO_XAC_MINH = "PENDING_VERIFICATION"
#: Lệnh thu gộp đã chốt lựa chọn nhưng không còn khoản nào phòng khám thu.
KHONG_CON_KHOAN = "KHONG_CON_KHOAN"
#: Hành động trong command_receipt của lệnh thu tiền dịch vụ.
_THU_DICH_VU = "payment.record.dich_vu"
# Mã nguyên nhân cần đối soát (CP6) — đúng các mã DB chấp nhận
# (payment_cycle_doi_soat_ma_hop_le). Thêm mã = thêm vào CHECK cùng lúc.
DOI_SOAT_HOA_DON_DOI = "HOA_DON_DOI"
DOI_SOAT_CHUA_GHI_BAN = "CHUA_GHI_BAN"
#: Ngân hàng báo nhận khác phần chuyển khoản của lần thu (G4d, R1).
DOI_SOAT_SO_TIEN_LECH = "SO_TIEN_LECH"


def doc_so_thuc_nhan(raw: object) -> int | None:
    """Số tiền ngân hàng thật nhận người bấm gõ: trống → None (không khai);
    số nguyên đồng ≥ 0; rác → ValidationError (tiền không đoán)."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    if isinstance(raw, bool):
        raise ValidationError("Số tiền ngân hàng nhận phải là một con số.")
    try:
        so = int(str(raw).strip().replace(".", "").replace(",", ""))
    except ValueError:
        raise ValidationError("Số tiền ngân hàng nhận phải là một con số.") from None
    if so < 0 or so > 10_000_000_000:
        raise ValidationError("Số tiền ngân hàng nhận không hợp lệ.")
    return so


MIN_VOID_REASON_LENGTH = 5
MAX_VOID_REASON_LENGTH = 500


def allowed_kinds(role: ClinicRole) -> frozenset[str]:
    """Return payment kinds a role may act on.

    This mirrors ``allowedKinds`` in the dashboard payment route.
    """
    if role is ClinicRole.CASHIER_THUOC:
        return frozenset({"thuoc"})
    if role is ClinicRole.CASHIER_DV:
        return frozenset({"dich_vu"})
    # Dược sĩ thu tiền thuốc ở quầy thuốc (bảng "màn mặc định theo vai" Tuyền
    # chốt 23/09: "Thu tiền thuốc + Kho thuốc → Dược sĩ"). Rà quyền nhóm 6.
    if role is ClinicRole.PHARMACIST:
        return frozenset({"thuoc"})
    # LỄ TÂN KIÊM THU NGÂN ở Kim Ngưu (Tuyền 16/09/2026): quầy tiếp đón thu tiền
    # dịch vụ, quầy thuốc thu tiền thuốc — cùng một vai đứng cả hai quầy.
    if role in (ClinicRole.CASHIER, ClinicRole.MANAGEMENT, ClinicRole.RECEPTION):
        return PAYMENT_KINDS
    return frozenset()


#: AI HUỶ ĐƯỢC PHIẾU NGƯỜI KHÁC THU (mở full lego, Tuyền 30/09/2026: "lúc nào,
#: ai thu cũng được"). Trước đây (15/09) chỉ chính người thu hoặc vai Quản lý —
#: nay ai có quyền thu loại tiền ấy (`_assert_kind_allowed`) huỷ được. Vết không
#: mất: lý do bắt buộc, dòng phiếu giữ nguyên (VOIDED + void_reason + người huỷ),
#: sự kiện `payment.voided`. Đặt False là về luật 15/09 (người thu hoặc Quản lý).
HUY_PHIEU_NGUOI_KHAC = True


def huy_duoc_phieu_nguoi_khac(identity: StaffIdentity) -> bool:
    """Huỷ được phiếu do người KHÁC thu không (đã qua cửa quyền thu loại ấy)."""
    return (
        HUY_PHIEU_NGUOI_KHAC
        or identity.co_vai({ClinicRole.MANAGEMENT})
        or bool(identity.cashier_head_scope)
    )


#: Loại tiền → quyền thu / huỷ / xác minh (24/09/2026). `allowed_kinds` bên
#: trên chỉ còn cho màn thu ngân chọn ô hiển thị theo vai.
QUYEN_THU: dict[str, str] = {
    "dich_vu": "payment.service.collect",
    "thuoc": "payment.medicine.collect",
}


def normalize_amount(raw: object) -> int | None:
    """Round a finite, positive number to an int; anything else → None.

    A payment for zero đồng is not a payment. ``bool`` is rejected even though
    it is an ``int`` subclass. (Giảm 100% không đi qua đây: client luôn gửi TỔNG
    GỐC; số phải thu sau giảm do máy chủ tính.)
    """
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)) and math.isfinite(raw):
        rounded = round(raw)
        return rounded if rounded > 0 else None
    return None


#: Lý do giảm: chữ tự do, bắt buộc, chặn ở đây (DB chỉ ép "không rỗng").
LY_DO_GIAM_TOI_DA = 500


def _validate_discount_input(
    discount_type: str | None,
    discount_value: float | None,
    discount_reason: str | None,
) -> dict[str, Any] | None:
    """Chuẩn hoá tham số giảm giá từ client. Thuần. ``None`` = không giảm.

    Rác (NaN, ∞, âm, loại lạ, thiếu lý do) → ValidationError, không bao giờ 500.
    """
    if discount_type is None and discount_value is None:
        return None
    if discount_type is None or discount_value is None:
        raise ValidationError("Loại giảm giá và giá trị giảm phải đi đôi.")
    if discount_type not in ("AMOUNT", "PERCENT"):
        raise ValidationError("Loại giảm giá phải là số tiền hoặc phần trăm.")
    if isinstance(discount_value, bool) or not math.isfinite(discount_value):
        raise ValidationError("Giá trị giảm phải là một số hữu hạn.")
    val = Decimal(str(discount_value))
    if val <= 0:
        raise ValidationError("Giá trị giảm phải lớn hơn 0.")
    if discount_type == "PERCENT" and val > 100:
        raise ValidationError("Phần trăm giảm phải từ 0 đến 100.")
    reason = (discount_reason or "").strip()
    if not reason:
        raise ValidationError("Phải ghi lý do giảm giá.")
    if len(reason) > LY_DO_GIAM_TOI_DA:
        raise ValidationError(f"Lý do giảm giá tối đa {LY_DO_GIAM_TOI_DA} ký tự.")
    return {"type": discount_type, "value": val, "reason": reason}


def _ap_giam(hoa_don: HoaDon, giam: dict[str, Any] | None) -> tuple[int, int, int]:
    """``(tổng_gốc, tiền_giảm, phải_thu)``. Thuần."""
    if giam is None:
        return hoa_don.tong, 0, hoa_don.tong
    return ap_giam_gia(hoa_don, giam["type"], giam["value"])


#: Hoàn tác lần thu không bắt gõ lý do (Tuyền 01/10/2026: mở cho người đứng
#: quầy làm lại thao tác sai). Sổ vẫn cần một câu (CHECK 5–500 ký tự của
#: payment_cycle) — để trống thì ghi câu này; ai/lúc nào nằm ở closed_by/at.
LY_DO_HOAN_TAC_MAC_DINH = "Hoàn tác lần thu (thao tác nhầm)"


def ly_do_hoan_tac(raw: object) -> str:
    """Lý do TUỲ CHỌN của hoàn tác → câu ghi sổ (luôn 5–500 ký tự). Thuần.

    Rỗng / không phải chuỗi → câu mặc định; ngắn quá (vd "sai") → "Hoàn tác:
    sai"; dài quá → cắt 500.
    """
    s = " ".join(raw.split()) if isinstance(raw, str) else ""
    if not s:
        return LY_DO_HOAN_TAC_MAC_DINH
    if len(s) < MIN_VOID_REASON_LENGTH:
        s = f"Hoàn tác: {s}"
    return s[:MAX_VOID_REASON_LENGTH]


def ly_do_khong_hoan_tac(status: object, kind: object, co_hoan: object) -> str | None:
    """Vì sao lần thu này KHÔNG có nút Hoàn tác; ``None`` = có. Thuần.

    Cùng luật với ``hoan_tac`` (void_payment / huy_cho_xac_minh): đã hoàn tác
    rồi thì thôi; phiếu DỊCH VỤ đã có khoản hoàn thì đi đường hoàn tiền (huỷ
    nữa là trả khách hai lần). Quyền thu từng loại do nơi gọi kiểm.
    """
    if status in ("VOIDED", "CANCELLED"):
        return "Lần thu này đã hoàn tác."
    if status not in ("PAID", CHO_XAC_MINH):
        return "Lần thu này không còn hiệu lực."
    if kind == "dich_vu" and co_hoan:
        return "Phiếu đã có khoản hoàn tiền — xử lý theo đường hoàn tiền."
    return None


def normalize_void_reason(raw: object) -> str | None:
    """Return a trimmed, bounded financial-reversal reason or ``None``."""
    if not isinstance(raw, str):
        return None
    normalized = raw.strip()
    if not MIN_VOID_REASON_LENGTH <= len(normalized) <= MAX_VOID_REASON_LENGTH:
        return None
    return normalized


class PaymentService:
    """Record and void visit payments over the asyncpg pool."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def _assert_kind_allowed(
        self, kind: str, identity: StaffIdentity, visit_id: str
    ) -> None:
        """Thu / huỷ / xác minh một loại tiền hỏi QUYỀN của loại ấy (24/09/2026).

        Trước đây theo vai (`allowed_kinds`): người được cấp khối "Thu tiền dịch
        vụ" mà khác vai thì thu được (lệnh thu hỏi quyền) nhưng không huỷ / xác
        minh được chính phiếu mình thu. Nay cùng một câu hỏi cho mọi thao tác.
        """
        if kind not in PAYMENT_KINDS:
            raise SafetyGateError(f"Loại thanh toán không hợp lệ: {kind!r}")
        async with self._pool.acquire() as conn:
            if not head_money_grant(identity, kind, visit_id) and not await can(
                conn, identity, QUYEN_THU[kind]
            ):
                logger.info(
                    "payment_kind_forbidden", role=identity.role.value, kind=kind
                )
                raise SafetyGateError(
                    "Bạn không có quyền thu loại tiền này"
                    f" (“{tra_quyen(QUYEN_THU[kind]).ten}”)."
                )

    async def record_payment(
        self,
        *,
        visit_id: str,
        kind: str,
        amount: object,
        clinic_patient_id: str | None,
        identity: StaffIdentity,
        bill_revision: str | None = None,
        method: str = "CASH",
        idempotency_key: str | None = None,
        chon: Mapping[str, Any] | None = None,
        phan: object = None,
        quay: str | None = None,
        discount_type: str | None = None,
        discount_value: float | None = None,
        discount_reason: str | None = None,
    ) -> dict[str, Any]:
        """Một LẦN THU (payment_cycle) cho ``(visit_id, kind)``.

        ``quay`` (01/10/2026): quầy màn đang đứng — khác ``kind`` thì 409
        ``QUAY_KHAC_LOAI`` (``kiem_quay``); thuốc và dịch vụ thu riêng hẳn.

        ``phan`` (01/10/2026): chia lần thu theo hình thức — ``[{hinh_thuc,
        so_tien, khach_dua?}]`` (Tiền mặt + Chuyển khoản). Tổng phải đúng số máy
        chủ tính; có phần chuyển khoản thì cả lần thu là chuyển khoản (chờ xác
        minh). Không gửi = một phần theo ``method``. ``QR`` cũ = Chuyển khoản.

        Tiền mặt → PAID ngay (nhân viên bấm "đã nhận đủ" là bằng chứng). Chuyển
        khoản / QR → lần thu CHỜ XÁC MINH, chưa PAID; xem ``xac_minh_dien_tu``.
        Trả ``{"payment_cycle_id", "status"}``.

        SỐ TIỀN DO MÁY CHỦ TÍNH (contract tiền–thuốc C3, 19/09/2026). Hoá đơn
        dựng lại trong chính giao dịch này (`bill_service.tinh_hoa_don`);
        ``amount`` và ``bill_revision`` của trình duyệt chỉ để ĐỐI CHIẾU — lệch
        thì từ chối (BILL_CHANGED), không bao giờ ghi số trình duyệt gửi.

        ``chon`` (chỉ tiền dịch vụ — quầy MỘT hoá đơn, 27/09/2026): lựa chọn
        dịch vụ khách đang nhìn ``{order_ids_seen, selected_order_ids,
        expected_selection_revision}``. Có thì bấm Thu = MÁY CHỦ chốt lựa chọn
        (bỏ tick → NOT_SELECTED) rồi ghi sổ trong CÙNG một giao dịch — hỏng một
        bước thì không bước nào được ghi.

        Raises SafetyGateError (403) if the kind is not allowed for the role,
        NotFoundError (404) if the visit/appointment is missing, and
        ConflictError (409) if the doctor has not finished the exam yet.
        """
        kiem_quay(quay, kind)
        if kind == "dich_vu":
            # Tiền DỊCH VỤ hỏi QUYỀN `payment.service.collect` trong chính giao
            # dịch thu (CORE-B3, 23/09/2026) — xem `_thu_dich_vu`. Tiền thuốc
            # hỏi `payment.medicine.collect` (24/09/2026).
            if kind not in PAYMENT_KINDS:
                raise SafetyGateError(f"Loại thanh toán không hợp lệ: {kind!r}")
        else:
            await self._assert_kind_allowed(kind, identity, visit_id)
        if method not in PAYMENT_METHODS:
            raise ValidationError(f"Phương thức thanh toán không hợp lệ: {method!r}")
        ds_phan = doc_phan(phan)
        # QR gộp vào Chuyển khoản (01/10/2026): sổ chỉ còn ghi CASH / TRANSFER.
        method = (
            hinh_thuc_chinh(ds_phan) if ds_phan else (chuan_hinh_thuc(method) or method)
        )

        so_trinh_duyet: int | None = None
        if amount is not None:
            so_trinh_duyet = normalize_amount(amount)
            if so_trinh_duyet is None:
                raise ValidationError("Số tiền phải là số hữu hạn lớn hơn 0")

        # Validate discount params early (trước giao dịch)
        giam_input = _validate_discount_input(
            discount_type, discount_value, discount_reason
        )

        if kind == "dich_vu":
            return await self._thu_dich_vu(
                visit_id=visit_id,
                clinic_patient_id=clinic_patient_id,
                identity=identity,
                bill_revision=bill_revision,
                method=method,
                so_trinh_duyet=so_trinh_duyet,
                idempotency_key=idempotency_key,
                chon=chon,
                phan=ds_phan,
                giam=giam_input,
            )
        if chon is not None:
            raise ValidationError("Lựa chọn dịch vụ chỉ đi kèm lần thu tiền dịch vụ.")

        tu_giao: KetQuaTuGiao | None = None
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                status_row = await _khoa_luot_thu(conn, visit_id, identity)
                authoritative_patient_id = _kiem_luot_thu(
                    status_row, clinic_patient_id, can_kham_xong=False, kind=kind
                )
                # CP3: khoá visit → dòng đơn → phân lô → lô, trước payment_cycle.
                phan_lo: list[PhanLo] = []
                if kind == "thuoc" and dung_kho_thuoc_khi_thanh_toan():
                    phan_lo = await khoa_ban_thuoc(
                        conn,
                        clinic_id=identity.clinic_id,
                        visit_id=visit_id,
                        payment_cycle_id=None,
                    )

                cho = await conn.fetchrow(
                    """
                    SELECT payment_cycle_id, bill_revision, method, amount
                      FROM payment_cycle
                     WHERE clinic_id = $1::uuid AND visit_id = $2::uuid
                       AND kind = $3 AND status = 'PENDING_VERIFICATION'
                     FOR UPDATE
                    """,
                    identity.clinic_id,
                    visit_id,
                    kind,
                )
                if cho is not None:
                    if (
                        bill_revision is not None
                        and bill_revision == cho["bill_revision"]
                        and method == cho["method"]
                    ):
                        return {
                            "payment_cycle_id": str(cho["payment_cycle_id"]),
                            "status": CHO_XAC_MINH,
                        }
                    raise ConflictError(
                        "Khoản này đang có một lần chuyển khoản/QR chờ xác minh — "
                        "xác minh đã nhận tiền hoặc huỷ lần chờ trước khi thu lại."
                    )

                existing_payment = await conn.fetchrow(
                    """
                    SELECT id, status, amount, payment_cycle_id,
                           clinic_patient_id, bill_revision
                      FROM payment
                     WHERE visit_id = $1::uuid
                       AND kind = $2
                       AND clinic_id = $3::uuid
                     FOR UPDATE
                    """,
                    visit_id,
                    kind,
                    identity.clinic_id,
                )
                if (
                    existing_payment is not None
                    and existing_payment["status"] == "PAID"
                ):
                    if (
                        str(existing_payment["clinic_patient_id"] or "")
                        != authoritative_patient_id
                    ):
                        raise ConflictError(
                            "Khoản đã thu đang gắn sai bệnh nhân — "
                            "hãy hoàn tác trước khi thu lại"
                        )
                    # ĐÃ THU — xét TRƯỚC khi tính hoá đơn hiện tại (review CP1
                    # #4). Lần gửi lại của CHÍNH hoá đơn đã thu (cùng revision,
                    # cùng số nếu có gửi) là thành công, kể cả khi bảng giá đã đổi
                    # sau đó. Hoá đơn KHÁC — dù cùng tổng tiền — không bao giờ
                    # được coi là đã trả.
                    da_luu = existing_payment["bill_revision"]
                    if bill_revision is not None:
                        cung_hoa_don = bill_revision == da_luu
                    else:
                        # Client cũ không gửi revision: chỉ nhận lại phiếu trước
                        # CP1 (chưa có revision) với đúng số tiền đã thu.
                        cung_hoa_don = (
                            da_luu is None
                            and so_trinh_duyet is not None
                            and so_trinh_duyet == existing_payment["amount"]
                        )
                    if not cung_hoa_don or (
                        so_trinh_duyet is not None
                        and so_trinh_duyet != existing_payment["amount"]
                    ):
                        raise ConflictError(
                            "Khoản này đã thu theo một hoá đơn khác — cần xử lý "
                            "tài chính: hãy hoàn tác phiếu thu trước khi thu lại"
                        )
                    # Lần gửi lại y hệt đã ghi rồi — ghi lại = thu hai lần.
                    return {
                        "payment_cycle_id": str(existing_payment["payment_cycle_id"]),
                        "status": "PAID",
                    }
                # Hai quầy giành lô cuối: khoá lô TRƯỚC khi dựng hoá đơn (30/11).
                await khoa_lo_cua_luot(conn, clinic_id=identity.clinic_id,
                                       visit_id=visit_id,
                                       co_so_du_phong=identity.location_id)  # fmt: skip
                hoa_don = await tinh_hoa_don(
                    conn, clinic_id=identity.clinic_id, visit_id=visit_id, kind=kind
                )
                if hoa_don.van_de:
                    raise ValidationError(
                        "Chưa thu được — " + "; ".join(hoa_don.van_de)
                    )
                # ── Giảm giá (13/10/2026) ────────────────────────────────
                original_amount, discount_amount, normalized = _ap_giam(
                    hoa_don, giam_input
                )
                if original_amount <= 0:
                    # Hoá đơn rỗng / toàn dòng 0đ: không có gì để thu (và cũng
                    # không có gì để giảm — `_ap_giam` đã từ chối giảm ở trên).
                    raise ValidationError("Lượt này không có khoản nào để thu.")
                if bill_revision is not None and bill_revision != hoa_don.revision:
                    raise BillChangedError(
                        "Hoá đơn vừa thay đổi (chỉ định, số lượng hoặc giá) — "
                        "tải lại rồi thu theo hoá đơn mới."
                    )
                if so_trinh_duyet is not None and so_trinh_duyet != original_amount:
                    raise BillChangedError(
                        f"Số tiền {so_trinh_duyet:,}đ khác hoá đơn máy chủ "
                        f"{original_amount:,}đ — tải lại rồi thu theo hoá đơn mới."
                    )
                if kind == "thuoc" and dung_kho_thuoc_khi_thanh_toan():
                    # CP3: thuốc chỉ thu được khi mọi dòng đã có đủ lô, lô còn
                    # hạn và còn khả dụng — thu xong là bán.
                    can = await can_theo_hoa_don(
                        conn,
                        clinic_id=identity.clinic_id,
                        dong=[
                            (d.source_id, d.ten, d.so_luong)
                            for d in hoa_don.dong
                            if d.source_type == "prescription"
                        ],
                    )
                    phan_lo = [p for p in phan_lo if p.prescription_id in can]
                    van_de = await van_de_phan_lo(
                        conn,
                        clinic_id=identity.clinic_id,
                        can=can,
                        phan_lo=phan_lo,
                        da_giu=False,
                        hom_nay=now_vn().date(),
                    )
                    if van_de:
                        raise ValidationError(
                            "Chưa thu được tiền thuốc — " + "; ".join(van_de)
                        )

                # Giảm hết (0đ): PAID ngay, không chia hình thức (bảng chia ép
                # so_tien > 0), không chờ xác minh.
                mien_phi = normalized == 0
                if mien_phi:
                    method = "CASH"
                phan_ghi = [] if mien_phi else ap_phan(ds_phan, method, normalized)
                tk_nhan = await _tai_khoan_nhan(conn, identity, visit_id, phan_ghi)
                cycle_id = str(uuid.uuid4())
                dien_tu = method in DIEN_TU and not mien_phi
                await conn.execute(
                    """
                    INSERT INTO payment_cycle (
                        payment_cycle_id, clinic_id, visit_id, kind, amount,
                        bill_revision, method, status, created_by,
                        paid_at, confirmed_by,
                        discount_type, discount_value, discount_amount,
                        discount_reason, discount_by, original_amount,
                        tai_khoan_nhan_id
                    )
                    VALUES ($1::uuid, $2::uuid, $3::uuid, $4, $5, $6, $7, $8,
                            $9::uuid,
                            CASE WHEN $8 = 'PAID' THEN now() END,
                            CASE WHEN $8 = 'PAID' THEN $9::uuid END,
                            $10, $11, $12, $13, $14::uuid, $15, $16::uuid)
                    """,
                    cycle_id,
                    identity.clinic_id,
                    visit_id,
                    kind,
                    normalized,
                    hoa_don.revision,
                    method,
                    CHO_XAC_MINH if dien_tu else "PAID",
                    identity.staff_id,
                    giam_input["type"] if giam_input else None,
                    giam_input["value"] if giam_input else None,
                    discount_amount,
                    giam_input["reason"] if giam_input else None,
                    identity.staff_id if giam_input else None,
                    original_amount if giam_input else None,
                    tk_nhan,
                )
                await _ghi_phan(conn, identity.clinic_id, cycle_id, phan_ghi)
                payment_id: str | None = None
                if not dien_tu:
                    payment_id = await _ghi_da_thu(
                        conn,
                        cycle_id=cycle_id,
                        visit_id=visit_id,
                        kind=kind,
                        amount=normalized,
                        bill_revision=hoa_don.revision,
                        patient_id=authoritative_patient_id,
                        identity=identity,
                        method=method,
                        reference=None,
                        mien_phi=mien_phi,
                    )
                await _ghi_anh_hoa_don(
                    conn,
                    clinic_id=identity.clinic_id,
                    payment_id=payment_id,
                    payment_cycle_id=cycle_id,
                    hoa_don=hoa_don,
                    discount_amount=discount_amount,
                )
                await dong_bo_ban_vat_tu(conn, identity, visit_id, lan_thu=cycle_id)
                if kind == "thuoc" and payment_id is not None:
                    # Tiền mặt: đã nhận VÀ ảnh chụp hoá đơn đã ghi → so bản
                    # thanh toán cuối với đơn (Tuyền 24/09/2026).
                    await _phat_thuoc_bi_bo(
                        conn, identity=identity, visit_id=visit_id, cycle_id=cycle_id
                    )
                if kind == "thuoc" and payment_id is not None and not phan_lo:
                    # Thu xong là giao luôn: trừ kho quầy ngay (Tuyền 16/11/2026).
                    tu_giao = await tu_giao_khi_thu(
                        conn, identity=identity, cycle_id=cycle_id
                    )
                if phan_lo:
                    # Chờ xác minh: phân lô thành phần GIỮ của lần thu này.
                    # Tiền mặt: PAID ngay → bán luôn, cùng giao dịch.
                    await gan_lan_thu(
                        conn,
                        clinic_id=identity.clinic_id,
                        cycle_id=cycle_id,
                        phan_lo=phan_lo,
                    )
                    if not dien_tu:
                        await ghi_ban(
                            conn,
                            clinic_id=identity.clinic_id,
                            cycle_id=cycle_id,
                            staff_id=identity.staff_id,
                            phan_lo=phan_lo,
                        )
                if dien_tu:
                    await _log_payment_event(
                        conn,
                        event_type="payment.pending_verification",
                        payment_id=cycle_id,
                        payment_cycle_id=cycle_id,
                        visit_id=visit_id,
                        kind=kind,
                        amount=normalized,
                        identity=identity,
                        method=method,
                    )
        logger.info(
            "payment_recorded",
            visit_id=visit_id,
            kind=kind,
            method=method,
            by_staff_id=identity.staff_id,
        )
        if tu_giao is not None:
            await ghi_loi_tu_giao(self._pool, tu_giao)
        return {
            "payment_cycle_id": cycle_id,
            "status": CHO_XAC_MINH if dien_tu else "PAID",
            # Dòng thuốc chưa tự giao được lúc thu — màn nhắc bấm Giao.
            "tu_giao_bo_qua": tu_giao.bo_qua if tu_giao else [],
        }

    async def _thu_dich_vu(
        self,
        *,
        visit_id: str,
        clinic_patient_id: str | None,
        identity: StaffIdentity,
        bill_revision: str | None,
        method: str,
        so_trinh_duyet: int | None,
        idempotency_key: str | None,
        chon: Mapping[str, Any] | None = None,
        phan: Sequence[PhanThu] | None = None,
        giam: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Một lần thu TIỀN DỊCH VỤ theo OUTSTANDING BILL (Lifecycle v1 Slice 3).

        Nhiều lần thu PAID trên một lượt là hợp lệ: mỗi lần chỉ thu phần còn nợ
        (tiền khám nếu chưa phủ + chỉ định khách đã chọn mà chưa phủ). Chốt DB
        ``payment_bill_line_mot_lan_phu`` bảo đảm một dòng không bị phủ hai lần,
        kể cả khi hai người thu cùng lúc.

        BIÊN NHẬN TRONG CÙNG GIAO DỊCH (CHECKPOINT §5): khoá lượt → đọc biên
        nhận → (gửi lại thì trả đúng kết quả cũ) → dựng hoá đơn → ghi lần thu +
        ảnh chụp + sự kiện + biên nhận → commit. Đọc biên nhận TRƯỚC khi dựng
        hoá đơn: lần đầu có thể đã commit (các dòng đã thành "đã phủ", hoá đơn
        còn nợ đã đổi) rồi mới mất phản hồi.
        """
        if not idempotency_key:
            raise ValidationError(
                "Thiếu Idempotency-Key — mỗi lần bấm thu tiền dịch vụ phải mang"
                " một khoá (gửi lại cùng thao tác thì dùng lại khoá cũ)."
            )
        payload: dict[str, Any] = {
            "visit_id": visit_id,
            "kind": "dich_vu",
            "clinic_patient_id": clinic_patient_id,
            "bill_revision": bill_revision,
            "method": method,
            "amount": so_trinh_duyet,
        }
        if phan:
            # Chỉ thêm khi có: lần thu một hình thức giữ nguyên dấu băm cũ.
            payload["phan"] = [p.ra_dict() for p in phan]
        if giam:
            # Idempotency payload bao gồm lựa chọn giảm giá (review 13/10).
            payload["discount"] = {
                "type": giam["type"],
                "value": str(giam["value"]),
                "reason": giam["reason"],
            }
        lua_chon = None
        if chon is not None:
            # Kiểm hình dạng TRƯỚC khi mở giao dịch — cùng luật lệnh xác nhận.
            lua_chon = validate_input(
                visit_id=visit_id,
                order_ids_seen=chon.get("order_ids_seen"),
                selected_order_ids=chon.get("selected_order_ids"),
                expected_selection_revision=chon.get("expected_selection_revision"),
                idempotency_key=idempotency_key,
            )
            if lua_chon.order_ids_seen:
                # Chỉ thêm khi có: payload cũ (không lựa chọn) giữ nguyên dấu băm.
                payload["chon"] = lua_chon.payload()
            else:
                lua_chon = None
        async with self._pool.acquire() as conn:
            try:
                async with conn.transaction():
                    if not head_money_grant(identity, "dich_vu", visit_id):
                        await doi_quyen(conn, identity, "payment.service.collect")
                    status_row = await _khoa_luot_thu(conn, visit_id, identity)
                    cached = await bien_nhan_doc(
                        conn, identity, _THU_DICH_VU, idempotency_key, payload
                    )
                    if cached is not None:
                        return cached
                    patient_id = _kiem_luot_thu(
                        status_row, clinic_patient_id, can_kham_xong=False
                    )
                    kq_chon: dict[str, Any] | None = None
                    if lua_chon is not None:
                        kq_chon = await _chot_lua_chon(conn, identity, lua_chon)
                    kq = await self._ghi_lan_thu_dich_vu(
                        conn,
                        visit_id=visit_id,
                        patient_id=patient_id,
                        identity=identity,
                        bill_revision=bill_revision,
                        method=method,
                        so_trinh_duyet=so_trinh_duyet,
                        chi_chot_khi_rong=kq_chon is not None,
                        phan=phan,
                        giam=giam,
                    )
                    if kq_chon is not None:
                        kq["chon"] = kq_chon
                    await bien_nhan_ghi(
                        conn,
                        identity,
                        _THU_DICH_VU,
                        idempotency_key,
                        payload,
                        visit_id,
                        kq,
                    )
            except asyncpg.UniqueViolationError as exc:
                # Chốt DB chống phủ trùng / một lần chờ xác minh: người khác vừa
                # thu đúng các dòng này. Cả giao dịch đã lùi — không ghi gì.
                raise ConflictError(
                    "Khoản dịch vụ này vừa được thu ở một lần thu khác — tải lại"
                    " để thấy phần còn nợ."
                ) from exc
        logger.info(
            "payment_recorded",
            visit_id=visit_id,
            kind="dich_vu",
            method=method,
            by_staff_id=identity.staff_id,
        )
        return kq

    async def _ghi_lan_thu_dich_vu(
        self,
        conn: asyncpg.Connection,
        *,
        visit_id: str,
        patient_id: str,
        identity: StaffIdentity,
        bill_revision: str | None,
        method: str,
        so_trinh_duyet: int | None,
        chi_chot_khi_rong: bool = False,
        phan: Sequence[PhanThu] | None = None,
        giam: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        cho = await conn.fetchrow(
            """
            SELECT payment_cycle_id, bill_revision, method
              FROM payment_cycle
             WHERE clinic_id = $1::uuid AND visit_id = $2::uuid
               AND kind = 'dich_vu' AND status = 'PENDING_VERIFICATION'
             FOR UPDATE
            """,
            identity.clinic_id,
            visit_id,
        )
        if cho is not None:
            # Một lần chờ xác minh tại một thời điểm. Gửi lại ĐÚNG lần chờ ấy
            # (cùng hoá đơn, cùng phương thức) → trả lần chờ, không tạo lần hai.
            if (
                bill_revision is not None
                and bill_revision == cho["bill_revision"]
                and method == cho["method"]
            ):
                return {
                    "payment_cycle_id": str(cho["payment_cycle_id"]),
                    "status": CHO_XAC_MINH,
                }
            raise ConflictError(
                "Khoản này đang có một lần chuyển khoản/QR chờ xác minh — "
                "xác minh đã nhận tiền hoặc huỷ lần chờ trước khi thu lại."
            )
        hoa_don = await tinh_hoa_don(
            conn, clinic_id=identity.clinic_id, visit_id=visit_id, kind="dich_vu"
        )
        if hoa_don.van_de:
            raise ValidationError("Chưa thu được — " + "; ".join(hoa_don.van_de))
        if hoa_don.tong <= 0 and chi_chot_khi_rong:
            # Lệnh thu gộp mà sau khi chốt không còn khoản nào (khách bỏ hết,
            # hay chỉ còn dịch vụ khách trả đối tác): lựa chọn VẪN được lưu —
            # đó chính là việc cần làm (đối tác nhận việc khi khách chốt).
            if bill_revision is not None and bill_revision != hoa_don.revision:
                raise BillChangedError(
                    "Hoá đơn vừa thay đổi (chỉ định, lựa chọn của khách hoặc giá) —"
                    " tải lại rồi thu theo hoá đơn mới."
                )
            await ghi_chot_0d(conn, identity, visit_id, hoa_don)
            return {"payment_cycle_id": None, "status": KHONG_CON_KHOAN}
        if hoa_don.tong <= 0 and hoa_don.dong:
            # Còn dòng phòng khám thu nhưng tất cả 0đ (khám không tính tiền):
            # chốt để ghi nhận, khách đi tiếp như đã thu.
            if bill_revision is not None and bill_revision != hoa_don.revision:
                raise BillChangedError(
                    "Hoá đơn vừa thay đổi (chỉ định, lựa chọn của khách hoặc giá) —"
                    " tải lại rồi thu theo hoá đơn mới."
                )
            await ghi_chot_0d(conn, identity, visit_id, hoa_don)
            return {"payment_cycle_id": None, "status": KHONG_CON_KHOAN}
        # ── Giảm giá dịch vụ (13/10/2026) ──────────────────────────────
        original_amount, discount_amount, amount_after = _ap_giam(hoa_don, giam)
        if original_amount <= 0:
            if hoa_don.chi_doi_tac_thu:
                raise ValidationError(
                    "Phòng khám không còn khoản nào — dịch vụ còn lại khách trả"
                    " trực tiếp cho đối tác."
                )
            raise ValidationError("Lượt này không còn khoản dịch vụ nào phải thu.")
        if bill_revision is not None and bill_revision != hoa_don.revision:
            raise BillChangedError(
                "Hoá đơn vừa thay đổi (chỉ định, lựa chọn của khách hoặc giá) — "
                "tải lại rồi thu theo hoá đơn mới."
            )
        if so_trinh_duyet is not None and so_trinh_duyet != original_amount:
            raise BillChangedError(
                f"Số tiền {so_trinh_duyet:,}đ khác hoá đơn máy chủ "
                f"{original_amount:,}đ — tải lại rồi thu theo hoá đơn mới."
            )
        mien_phi = amount_after == 0
        if mien_phi:
            method = "CASH"
        phan_ghi = [] if mien_phi else ap_phan(phan, method, amount_after)
        tk_nhan = await _tai_khoan_nhan(conn, identity, visit_id, phan_ghi)
        cycle_id = str(uuid.uuid4())
        dien_tu = method in DIEN_TU and not mien_phi
        await conn.execute(
            """
            INSERT INTO payment_cycle (
                payment_cycle_id, clinic_id, visit_id, kind, amount,
                bill_revision, method, status, created_by, paid_at, confirmed_by,
                discount_type, discount_value, discount_amount,
                discount_reason, discount_by, original_amount, tai_khoan_nhan_id
            )
            VALUES ($1::uuid, $2::uuid, $3::uuid, 'dich_vu', $4, $5, $6, $7,
                    $8::uuid,
                    CASE WHEN $7 = 'PAID' THEN now() END,
                    CASE WHEN $7 = 'PAID' THEN $8::uuid END,
                    $9, $10, $11, $12, $13::uuid, $14, $15::uuid)
            """,
            cycle_id,
            identity.clinic_id,
            visit_id,
            amount_after,
            hoa_don.revision,
            method,
            CHO_XAC_MINH if dien_tu else "PAID",
            identity.staff_id,
            giam["type"] if giam else None,
            giam["value"] if giam else None,
            discount_amount,
            giam["reason"] if giam else None,
            identity.staff_id if giam else None,
            original_amount if giam else None,
            tk_nhan,
        )
        await _ghi_phan(conn, identity.clinic_id, cycle_id, phan_ghi)
        payment_id: str | None = None
        if not dien_tu:
            payment_id = await _ghi_da_thu(
                conn,
                cycle_id=cycle_id,
                visit_id=visit_id,
                kind="dich_vu",
                amount=amount_after,
                bill_revision=hoa_don.revision,
                patient_id=patient_id,
                identity=identity,
                method=method,
                reference=None,
                mien_phi=mien_phi,
            )
        await _ghi_anh_hoa_don(
            conn,
            clinic_id=identity.clinic_id,
            payment_id=payment_id,
            payment_cycle_id=cycle_id,
            hoa_don=hoa_don,
            discount_amount=discount_amount,
        )
        await dong_bo_ban_vat_tu(conn, identity, visit_id, lan_thu=cycle_id)
        if not dien_tu:
            await _phat_da_thu_dich_vu(
                conn,
                cycle_id=cycle_id,
                visit_id=visit_id,
                amount=amount_after,
                method=method,
                identity=identity,
            )
        if dien_tu:
            await _log_payment_event(
                conn,
                event_type="payment.pending_verification",
                payment_id=cycle_id,
                payment_cycle_id=cycle_id,
                visit_id=visit_id,
                kind="dich_vu",
                amount=amount_after,
                identity=identity,
                method=method,
            )
        return {
            "payment_cycle_id": cycle_id,
            "status": CHO_XAC_MINH if dien_tu else "PAID",
        }

    @staticmethod
    async def _khoa_lan_thu(
        conn: asyncpg.Connection,
        *,
        payment_cycle_id: str,
        visit_id: str,
        kind: str,
        identity: StaffIdentity,
    ) -> tuple[asyncpg.Record, list[PhanLo]]:
        """Khoá lượt rồi khoá ĐÚNG lần thu được nhắm (review CP2 #1).

        Không bao giờ tìm "lần thu hiện tại" theo (lượt, loại): một lệnh cũ đến
        muộn phải chạm đúng lần thu nó nhắm — A — chứ không trượt sang B vừa tạo
        sau. Lượt, loại, phòng khám vẫn được kiểm chéo.

        Tiền thuốc (CP3): giữa lượt và lần thu còn khoá dòng đơn → phân lô của
        lần thu này → lô, đúng thứ tự chung. Trả kèm các phân lô ấy.
        """
        luot = await conn.fetchrow(
            """
            SELECT v.clinic_patient_id
              FROM visit v
              LEFT JOIN appointment a
                ON a.id = v.appointment_id AND a.clinic_id = v.clinic_id
             WHERE v.visit_id = $1::uuid AND v.clinic_id = $2::uuid
             FOR UPDATE OF v
            """,
            visit_id,
            identity.clinic_id,
        )
        if luot is None:
            raise NotFoundError("Không tìm thấy lượt khám này.")
        phan_lo: list[PhanLo] = []
        if kind == "thuoc":
            phan_lo = await khoa_ban_thuoc(
                conn,
                clinic_id=identity.clinic_id,
                visit_id=visit_id,
                payment_cycle_id=payment_cycle_id,
            )
        lan = await conn.fetchrow(
            """
            SELECT payment_cycle_id, status, method, amount, bill_revision,
                   reference, can_doi_soat, doi_soat_ly_do, created_by, confirmed_by,
                   legacy, paid_at
              FROM payment_cycle
             WHERE payment_cycle_id = $1::uuid AND clinic_id = $2::uuid
               AND visit_id = $3::uuid AND kind = $4
             FOR UPDATE
            """,
            payment_cycle_id,
            identity.clinic_id,
            visit_id,
            kind,
        )
        if lan is None:
            raise NotFoundError("Không tìm thấy lần thu này của lượt khám.")
        return lan, phan_lo

    async def xac_minh_dien_tu(
        self,
        *,
        payment_cycle_id: str,
        visit_id: str,
        kind: str,
        reference: object,
        identity: StaffIdentity,
        quay: str | None = None,
        so_tien_thuc_nhan: object = None,
    ) -> dict[str, Any]:
        """Xác minh lần chuyển khoản/QR ĐÃ NHẬN TIỀN → PAID.

        Mã giao dịch ngân hàng là TUỲ CHỌN (Tuyền 24/09/2026: "không được bắt
        buộc điền mã mới cho thanh toán xong, open đi"). Có mã thì lưu làm bằng
        chứng; không có thì người bấm (`confirmed_by`) là dấu vết.

        SỐ NGÂN HÀNG THẬT NHẬN (G4d, R1 — Tuyền chốt C 14/10): BẮT XÁC NHẬN —
        màn điền sẵn phần chuyển khoản, thu ngân xác nhận hoặc sửa theo ngân
        hàng báo; thiếu → 422 (sau các kiểm quầy / loại / trạng thái; gửi lại
        cho lần đã xác minh vẫn như cũ). Khác phần chuyển khoản → vẫn ghi đã
        thu theo hoá đơn, lưu số thật nhận + mã đối soát ``SO_TIEN_LECH``;
        người đối soát quyết thu thêm / trả lại (máy không tự ghi nợ).

        GẮN VỚI ẢNH CHỤP CỦA LẦN THU (review CP2 #3): tiền khách chuyển là cho
        đúng hoá đơn đã chụp lúc tạo lần chờ, với đúng số tiền ấy. Hoá đơn hiện
        tại khác (bảng giá đổi trong lúc chờ…) KHÔNG phủ nhận tiền đã nhận — vẫn
        ghi đã thu theo ảnh chụp và bật `can_doi_soat` để xử lý tài chính sau.

        Gửi lại cùng mã cho lần đã xác minh → thành công như cũ (idempotent).
        HOLD: ai được xác minh (hiện: cùng các vai được thu loại tiền này).
        """
        kiem_quay(quay, kind)
        await self._assert_kind_allowed(kind, identity, visit_id)
        ma = (reference.strip() if isinstance(reference, str) else "") or None
        if ma is not None and len(ma) > 100:
            raise ValidationError("Mã giao dịch ngân hàng dài quá 100 ký tự.")
        thuc_nhan = doc_so_thuc_nhan(so_tien_thuc_nhan)
        tu_giao: KetQuaTuGiao | None = None
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                lan, phan_lo = await self._khoa_lan_thu(
                    conn,
                    payment_cycle_id=payment_cycle_id,
                    visit_id=visit_id,
                    kind=kind,
                    identity=identity,
                )
                if lan["status"] == "PAID":
                    # Gửi lại (mất phản hồi) — không mã, hay cùng mã → như cũ.
                    if ma is None or lan["reference"] == ma:
                        return {
                            "payment_cycle_id": payment_cycle_id,
                            "status": "PAID",
                            "can_doi_soat": lan["can_doi_soat"],
                            "doi_soat_ly_do": list(lan["doi_soat_ly_do"]),
                            "da_xac_minh_tu_truoc": True,
                        }
                    raise ConflictError(
                        "Lần thu này đã được xác minh với một mã giao dịch khác."
                    )
                if lan["status"] != CHO_XAC_MINH:
                    raise ConflictError(
                        "Lần thu này không còn chờ xác minh (đã huỷ) — "
                        "không xác minh được."
                    )
                if thuc_nhan is None:
                    # Tuyền chốt C (14/10): BẮT XÁC NHẬN số ngân hàng thật nhận —
                    # màn điền sẵn phần chuyển khoản, thu ngân xác nhận hoặc sửa.
                    raise ValidationError(
                        "Nhập số tiền ngân hàng thật nhận (đã điền sẵn phần"
                        " chuyển khoản — xác nhận hoặc sửa theo ngân hàng báo)."
                    )
                patient_id = await conn.fetchval(
                    "SELECT clinic_patient_id::text FROM visit"
                    " WHERE visit_id = $1::uuid AND clinic_id = $2::uuid",
                    visit_id,
                    identity.clinic_id,
                )
                if kind == "dich_vu":
                    # Slice 3 §6: ảnh chụp của CHÍNH lần chờ là khoản khách đang
                    # trả. Outstanding bill hiện tại đã loại các dòng ấy (vì lần
                    # chờ đang phủ chúng) và có thể có chỉ định MỚI của lần thu
                    # sau — so với nó thì luôn "lệch". Chỉ so đúng các nguồn đã
                    # chụp: nguồn đổi giá / đổi bên thu / bị huỷ mới là lệch.
                    hoa_don = await hoa_don_theo_anh_chup(
                        conn,
                        clinic_id=identity.clinic_id,
                        visit_id=visit_id,
                        cycle_id=payment_cycle_id,
                    )
                else:
                    hoa_don = await tinh_hoa_don(
                        conn,
                        clinic_id=identity.clinic_id,
                        visit_id=visit_id,
                        kind=kind,
                    )
                lech = hoa_don.revision != lan["bill_revision"]
                khong_ban_duoc: list[str] = []
                if kind == "thuoc" and bool(phan_lo) and not lan["legacy"]:
                    # Phân lô đã GIỮ từ lúc tạo lần chờ, nên bình thường luôn
                    # bán được. Nếu không (dữ liệu hỏng, lô hết hạn qua đêm):
                    # tiền thật vẫn ghi đã thu, KHÔNG ghi bán, bật đối soát.
                    can = await _can_theo_anh_chup(
                        conn, clinic_id=identity.clinic_id, cycle_id=payment_cycle_id
                    )
                    khong_ban_duoc = await van_de_phan_lo(
                        conn,
                        clinic_id=identity.clinic_id,
                        can=can,
                        phan_lo=phan_lo,
                        da_giu=True,
                        hom_nay=now_vn().date(),
                    )
                    # CP6 Q3: bác sĩ đã đính chính dòng đơn trong lúc lần thu
                    # còn chờ. Tiền thật vẫn ghi đã thu, nhưng dòng lịch sử KHÔNG
                    # nhận SALE mới (DB cũng chặn) → không ghi bán cả lần thu,
                    # đối soát CHUA_GHI_BAN. Bán dở một phần sẽ khó đối soát hơn.
                    khong_ban_duoc += await _dong_da_dinh_chinh(
                        conn, identity.clinic_id, phan_lo
                    )
                so_ck = so_tien_chuyen_khoan(
                    doc_phan_db(
                        await conn.fetchval(
                            "SELECT phan_thu_hieu_luc($1::uuid, $2::uuid, $3, $4)",
                            identity.clinic_id,
                            payment_cycle_id,
                            lan["method"],
                            lan["amount"],
                        )
                    ),
                    lan["method"],
                    int(lan["amount"]),
                )
                lech_so = thuc_nhan is not None and thuc_nhan != so_ck
                # CP6: mã NGUYÊN NHÂN, không chỉ cờ — lịch sử phải nói đúng vì
                # sao lần thu này cần đối soát. DB ép cờ = có ít nhất một mã.
                ly_do_doi_soat = [
                    ma_ld
                    for ma_ld, co in (
                        (DOI_SOAT_HOA_DON_DOI, lech),
                        (DOI_SOAT_CHUA_GHI_BAN, bool(khong_ban_duoc)),
                        (DOI_SOAT_SO_TIEN_LECH, lech_so),
                    )
                    if co
                ]
                can_doi_soat = bool(ly_do_doi_soat)
                payment_id = await _ghi_da_thu(
                    conn,
                    cycle_id=payment_cycle_id,
                    visit_id=visit_id,
                    kind=kind,
                    amount=int(lan["amount"]),
                    bill_revision=lan["bill_revision"],
                    patient_id=str(patient_id),
                    identity=identity,
                    method=lan["method"],
                    reference=ma,
                )
                await conn.execute(
                    """
                    UPDATE payment_cycle
                        SET status = 'PAID', paid_at = now(), confirmed_by = $2::uuid,
                            reference = $3, payment_id = $4::uuid, can_doi_soat = $5,
                            doi_soat_ly_do = $6::text[], so_tien_thuc_nhan = $7
                      WHERE payment_cycle_id = $1::uuid
                        AND status = 'PENDING_VERIFICATION'
                    """,
                    payment_cycle_id,
                    identity.staff_id,
                    ma,
                    payment_id,
                    can_doi_soat,
                    ly_do_doi_soat,
                    thuc_nhan,
                )
                if kind == "dich_vu":
                    await _phat_da_thu_dich_vu(
                        conn,
                        cycle_id=payment_cycle_id,
                        visit_id=visit_id,
                        amount=int(lan["amount"]),
                        method=str(lan["method"]),
                        identity=identity,
                    )
                if kind == "thuoc":
                    # Chuyển khoản / QR vừa xác minh: ảnh chụp hoá đơn đã ghi từ
                    # lúc tạo lần chờ — giờ tiền mới thật sự nhận.
                    await _phat_thuoc_bi_bo(
                        conn,
                        identity=identity,
                        visit_id=visit_id,
                        cycle_id=payment_cycle_id,
                    )
                    if not phan_lo:
                        # Tiền vừa nhận → giao luôn, trừ kho quầy (16/11/2026).
                        tu_giao = await tu_giao_khi_thu(
                            conn, identity=identity, cycle_id=payment_cycle_id
                        )
                if (
                    kind == "thuoc"
                    and bool(phan_lo)
                    and not lan["legacy"]
                    and not khong_ban_duoc
                ):
                    await ghi_ban(
                        conn,
                        clinic_id=identity.clinic_id,
                        cycle_id=payment_cycle_id,
                        staff_id=identity.staff_id,
                        phan_lo=phan_lo,
                    )
                if khong_ban_duoc:
                    await _log_payment_event(
                        conn,
                        event_type="payment.sale_not_applied",
                        payment_id=payment_id,
                        payment_cycle_id=payment_cycle_id,
                        visit_id=visit_id,
                        kind=kind,
                        amount=int(lan["amount"]),
                        identity=identity,
                        method=lan["method"],
                        note="; ".join(khong_ban_duoc),
                    )
                if lech or lech_so:
                    await _log_payment_event(
                        conn,
                        event_type="payment.reconciliation_needed",
                        payment_id=payment_id,
                        payment_cycle_id=payment_cycle_id,
                        visit_id=visit_id,
                        kind=kind,
                        amount=int(lan["amount"]),
                        identity=identity,
                        method=lan["method"],
                        note=(
                            f"Ngân hàng nhận {thuc_nhan:,}đ, phần chuyển khoản"
                            f" {so_ck:,}đ".replace(",", ".")
                            if lech_so
                            else None
                        ),
                    )
        if tu_giao is not None:
            await ghi_loi_tu_giao(self._pool, tu_giao)
        return {
            "payment_cycle_id": payment_cycle_id,
            "status": "PAID",
            "tu_giao_bo_qua": tu_giao.bo_qua if tu_giao else [],
            "can_doi_soat": can_doi_soat,
            "doi_soat_ly_do": ly_do_doi_soat,
            "so_tien_chuyen_khoan": so_ck,
            "so_tien_thuc_nhan": thuc_nhan,
        }

    async def huy_cho_xac_minh(
        self,
        *,
        payment_cycle_id: str,
        visit_id: str,
        kind: str,
        reason: object,
        identity: StaffIdentity,
        quay: str | None = None,
    ) -> dict[str, Any]:
        """Huỷ ĐÚNG lần chuyển khoản/QR chờ xác minh (khách không chuyển / chuyển
        sai). Không phải huỷ phiếu thu — chưa từng thu. Gửi lại cho lần đã huỷ
        → thành công như cũ."""
        kiem_quay(quay, kind)
        await self._assert_kind_allowed(kind, identity, visit_id)
        ly_do = normalize_void_reason(reason)
        if ly_do is None:
            raise ValidationError("Lý do huỷ phải có từ 5 đến 500 ký tự")
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                lan, phan_lo = await self._khoa_lan_thu(
                    conn,
                    payment_cycle_id=payment_cycle_id,
                    visit_id=visit_id,
                    kind=kind,
                    identity=identity,
                )
                if lan["status"] == "CANCELLED":
                    return {
                        "payment_cycle_id": payment_cycle_id,
                        "status": "CANCELLED",
                        "da_huy_tu_truoc": True,
                    }
                if lan["status"] != CHO_XAC_MINH:
                    raise ConflictError(
                        "Lần thu này không còn chờ xác minh — không huỷ lần chờ được."
                    )
                await conn.execute(
                    """
                    UPDATE payment_cycle
                       SET status = 'CANCELLED', closed_at = now(),
                           closed_by = $2::uuid, close_reason = $3
                     WHERE payment_cycle_id = $1::uuid
                       AND status = 'PENDING_VERIFICATION'
                    """,
                    payment_cycle_id,
                    identity.staff_id,
                    ly_do,
                )
                if phan_lo:
                    # Bỏ phần giữ lô của lần chờ; kế hoạch lô chép lại (chưa gắn).
                    await go_va_giu_ke_hoach(
                        conn,
                        clinic_id=identity.clinic_id,
                        staff_id=identity.staff_id,
                        ly_do=f"Huỷ lần chờ xác minh: {ly_do}",
                        phan_lo=phan_lo,
                    )
                await _log_payment_event(
                    conn,
                    event_type="payment.pending_cancelled",
                    payment_id=payment_cycle_id,
                    payment_cycle_id=payment_cycle_id,
                    visit_id=visit_id,
                    kind=kind,
                    amount=int(lan["amount"]),
                    identity=identity,
                    void_reason=ly_do,
                    method=lan["method"],
                )
                await _phat_hoan_tac(
                    conn,
                    identity=identity,
                    visit_id=visit_id,
                    cycle_id=payment_cycle_id,
                    kind=kind,
                    so_tien=int(lan["amount"]),
                    truoc=CHO_XAC_MINH,
                    ly_do=ly_do,
                )
                await dong_bo_ban_vat_tu(
                    conn, identity, visit_id, ly_do=f"Huỷ lần chờ xác minh: {ly_do}"
                )
        return {"payment_cycle_id": payment_cycle_id, "status": "CANCELLED"}

    async def void_payment(
        self,
        *,
        payment_cycle_id: str,
        visit_id: str,
        kind: str,
        reason: object,
        identity: StaffIdentity,
        quay: str | None = None,
    ) -> dict[str, Any]:
        """Huỷ ĐÚNG phiếu thu (lần thu) được nhắm — contract D2, review CP2 #1.

        Giữ nguyên dòng và sự kiện bất biến. AI HUỶ ĐƯỢC: ai có quyền thu loại
        tiền ấy (mở full lego 30/09/2026 — `huy_duoc_phieu_nguoi_khac`; luật cũ
        15/09: chính người đã thu phiếu đó, hoặc Quản lý). Lệnh cũ đến muộn nhắm A thì
        không bao giờ huỷ B; gửi lại cho A đã huỷ → thành công như cũ.
        """
        kiem_quay(quay, kind)
        await self._assert_kind_allowed(kind, identity, visit_id)
        normalized_reason = normalize_void_reason(reason)
        if normalized_reason is None:
            raise ValidationError("Lý do hoàn tác phải có từ 5 đến 500 ký tự")
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                lan, phan_lo = await self._khoa_lan_thu(
                    conn,
                    payment_cycle_id=payment_cycle_id,
                    visit_id=visit_id,
                    kind=kind,
                    identity=identity,
                )
                if lan["status"] == "VOIDED":
                    return {
                        "payment_cycle_id": payment_cycle_id,
                        "status": "VOIDED",
                        "da_huy_tu_truoc": True,
                    }
                if lan["status"] != "PAID":
                    raise ConflictError(
                        "Lần thu này chưa phải phiếu đã thu — không huỷ phiếu được."
                    )
                # Khoản hoàn chuyển khoản còn chờ: số phải trả khách chưa chốt được
                # (khoản ấy có thể thành công hoặc bị huỷ) — xử lý xong mới hoàn tác.
                if kind == "thuoc" and await conn.fetchval(
                    "SELECT EXISTS (SELECT 1 FROM payment_refund"
                    " WHERE clinic_id = $1::uuid AND payment_cycle_id = $2::uuid"
                    " AND status = 'PENDING')",
                    identity.clinic_id,
                    payment_cycle_id,
                ):
                    raise ConflictError(
                        "Phiếu này còn khoản hoàn chuyển khoản đang chờ — xác nhận "
                        "hoặc huỷ khoản hoàn đó trước khi hoàn tác."
                    )
                # Phiếu DỊCH VỤ huỷ không còn giữ phủ (thu lại được — 24/09/2026),
                # nên phiếu đã có khoản hoàn (đang chờ hoặc đã xong) không được
                # huỷ: huỷ thêm nữa là trả tiền khách hai lần. Tiền thuốc giữ
                # luật CP5 R7 riêng (đã hoàn vẫn huỷ được).
                if kind == "dich_vu" and await conn.fetchval(
                    "SELECT EXISTS (SELECT 1 FROM payment_refund"
                    " WHERE clinic_id = $1::uuid AND payment_cycle_id = $2::uuid"
                    " AND status IN ('PENDING', 'COMPLETED'))",
                    identity.clinic_id,
                    payment_cycle_id,
                ):
                    raise ConflictError(
                        "Phiếu này đã có khoản hoàn tiền — không huỷ phiếu được. "
                        "Xử lý tiếp theo đường hoàn tiền."
                    )
                if kind == "dich_vu":
                    payment = await _huy_hinh_chieu_dich_vu(
                        conn,
                        lan=lan,
                        visit_id=visit_id,
                        identity=identity,
                        reason=normalized_reason,
                    )
                else:
                    payment = await conn.fetchrow(
                        """
                        UPDATE payment
                           SET status = 'VOIDED',
                               voided_at = now(),
                               voided_by_staff_id = $4::uuid,
                               void_reason = $5,
                               updated_at = now()
                         WHERE visit_id = $1::uuid
                           AND kind = $2
                           AND clinic_id = $3::uuid
                           AND status = 'PAID'
                           AND payment_cycle_id = $7::uuid
                           AND ($6::boolean OR paid_by_staff_id = $4::uuid)
                        RETURNING id, amount, payment_cycle_id,
                                  paid_by_staff_id, paid_at
                        """,
                        visit_id,
                        kind,
                        identity.clinic_id,
                        identity.staff_id,
                        normalized_reason,
                        huy_duoc_phieu_nguoi_khac(identity),
                        payment_cycle_id,
                    )
                    if payment is None:
                        if await conn.fetchval(
                            "SELECT EXISTS (SELECT 1 FROM payment"
                            " WHERE visit_id = $1::uuid AND kind = $2"
                            " AND clinic_id = $3::uuid AND status = 'PAID'"
                            " AND payment_cycle_id = $4::uuid)",
                            visit_id,
                            kind,
                            identity.clinic_id,
                            payment_cycle_id,
                        ):
                            raise SafetyGateError(
                                "Chỉ thu ngân đã thu phiếu này (hoặc quản lý)"
                                " mới huỷ được."
                            )
                        raise ConflictError(
                            "Lần thu này không phải phiếu thu hiện hành của lượt — "
                            "không huỷ được từ đây."
                        )
                payment_id = str(payment["id"])
                try:
                    await conn.execute(
                        """
                        UPDATE payment_cycle
                           SET status = 'VOIDED', closed_at = now(),
                               closed_by = $2::uuid, close_reason = $3
                         WHERE payment_cycle_id = $1::uuid AND status = 'PAID'
                        """,
                        payment_cycle_id,
                        identity.staff_id,
                        normalized_reason,
                    )
                except asyncpg.CheckViolationError as e:
                    # Lần thu có tiền TRẢ TRƯỚC liệu trình mà buổi đã làm bằng
                    # tiền ấy (08/10/2026, #16) — Postgres từ chối.
                    raise loi_tien_lieu_trinh(
                        e, cau_phu_vuot=CAU_HUY_TRA_TRUOC_DA_DUNG
                    ) from None
                thuoc_ve_quay: dict[str, Any] | None = None
                if kind == "thuoc":
                    # Thuốc đã giao tự về quầy (Tuyền 31/10/2026): sổ ghi dòng đảo,
                    # dòng đơn về chưa giao, thu lại rồi giao lại được.
                    thuoc_ve_quay = await dao_giao_khi_huy_phieu(
                        conn,
                        identity=identity,
                        visit_id=visit_id,
                        payment_cycle_id=payment_cycle_id,
                        ly_do=normalized_reason,
                    )
                    phan_lo = [replace(p, handed_over_qty=Decimal(0)) for p in phan_lo]
                if phan_lo:
                    await dao_ban(
                        conn,
                        clinic_id=identity.clinic_id,
                        cycle_id=payment_cycle_id,
                        staff_id=identity.staff_id,
                        ly_do=f"Huỷ phiếu thu: {normalized_reason}",
                        phan_lo=phan_lo,
                    )
                # Serialize this void with any relay currently delivering the
                # invoice for the same payment cycle. If void wins, the pending
                # invoice becomes DEAD before a stale relay can send it; if relay
                # wins, invoice completes before void.
                await conn.execute(
                    """
                    SELECT pg_advisory_xact_lock(
                        hashtextextended($1::text, 0)
                    )
                    """,
                    pos_outbox.causal_lock_name(payment_cycle_id),
                )
                await pos_outbox.cancel_pending_invoice(
                    conn,
                    subject_id=payment_cycle_id,
                    clinic_id=identity.clinic_id,
                )
                # A POS that was told about the invoice has to be told it is
                # void; one that never heard of it will no-op.
                await pos_outbox.enqueue(
                    conn,
                    kind=pos_outbox.INVOICE_VOID,
                    subject_id=payment_cycle_id,
                    payload={
                        "clinic_reference": payment_cycle_id,
                        "payment_id": payment_id,
                        "kind": kind,
                        "visit_id": visit_id,
                        "void_reason": normalized_reason,
                    },
                    clinic_id=identity.clinic_id,
                )
                await _log_payment_event(
                    conn,
                    event_type="payment.voided",
                    payment_id=payment_id,
                    payment_cycle_id=payment_cycle_id,
                    visit_id=visit_id,
                    kind=kind,
                    amount=payment["amount"],
                    identity=identity,
                    void_reason=normalized_reason,
                    original_paid_by_staff_id=(
                        str(payment["paid_by_staff_id"])
                        if payment["paid_by_staff_id"] is not None
                        else None
                    ),
                    original_paid_at=payment["paid_at"],
                )
                await _phat_hoan_tac(
                    conn,
                    identity=identity,
                    visit_id=visit_id,
                    cycle_id=payment_cycle_id,
                    kind=kind,
                    so_tien=int(payment["amount"]),
                    truoc="PAID",
                    ly_do=normalized_reason,
                )
                await dong_bo_ban_vat_tu(
                    conn, identity, visit_id, ly_do=normalized_reason
                )
                tu_ghi_no = (
                    await _tu_ghi_no_sau_ve(
                        conn,
                        identity=identity,
                        visit_id=visit_id,
                        ly_do=normalized_reason,
                    )
                    if kind == "dich_vu"
                    else None
                )
                if kind == "thuoc":
                    # Lượt BÁN LẺ tự đóng lúc thu → hoàn tác thì mở lại để thu
                    # lại được (01/10/2026). Lượt khám thường: không làm gì.
                    await mo_lai_luot_ban_le(conn, identity=identity, visit_id=visit_id)
        logger.info(
            "payment_voided",
            visit_id=visit_id,
            kind=kind,
            payment_cycle_id=payment_cycle_id,
            by_staff_id=identity.staff_id,
        )
        return {
            "payment_cycle_id": payment_cycle_id,
            "status": "VOIDED",
            "tu_ghi_no": tu_ghi_no,
            "thuoc_ve_quay": thuoc_ve_quay,
        }

    async def xem_truoc_hoan_tac(
        self,
        *,
        payment_cycle_id: str,
        identity: StaffIdentity,
    ) -> dict[str, Any]:
        """Câu xác nhận của nút Hoàn tác — MÁY CHỦ tính số phải trả khách = đã thu
        − đã hoàn xong, không phải nguyên tổng phiếu. Chỉ đọc."""
        lan = await self._pool.fetchrow(
            """
            SELECT c.status, c.kind, c.amount,
                   coalesce((SELECT sum(r.amount) FROM payment_refund r
                              WHERE r.clinic_id = c.clinic_id
                                AND r.payment_cycle_id = c.payment_cycle_id
                                AND r.status = 'COMPLETED'), 0) AS da_hoan,
                   EXISTS (SELECT 1 FROM payment_refund r
                            WHERE r.clinic_id = c.clinic_id
                              AND r.payment_cycle_id = c.payment_cycle_id
                              AND r.status = 'PENDING') AS co_hoan_cho,
                   EXISTS (SELECT 1 FROM hoa_don_cong_ty h
                            WHERE h.clinic_id = c.clinic_id
                              AND h.payment_cycle_id = c.payment_cycle_id
                              AND h.bo_luc IS NULL) AS co_hoa_don_cong_ty,
                   EXISTS (SELECT 1 FROM hoa_don_misa_xuat_dong d
                             JOIN hoa_don_misa_xuat x
                               ON x.id = d.xuat_id AND x.clinic_id = d.clinic_id
                            WHERE d.clinic_id = c.clinic_id
                              AND d.payment_cycle_id = c.payment_cycle_id
                              AND x.huy_luc IS NULL) AS da_xuat_misa,
                   coalesce((SELECT sum(g.so_luong)
                               FROM thuoc_giao_chua_gan_lo g
                               JOIN prescription p
                                 ON p.id = g.prescription_id
                                AND p.clinic_id = g.clinic_id
                               /* rx:gom-ca-lich-su: đơn đã giao, kể cả đã đính chính */
                              WHERE g.clinic_id = c.clinic_id
                                AND p.visit_id = c.visit_id AND c.kind = 'thuoc'
                                AND g.drug_batch_id IS NULL AND g.huy_luc IS NULL), 0)
                   + coalesce((SELECT sum(-t.quantity - coalesce((
                                   SELECT sum(x.returned_qty) FROM drug_return x
                                    WHERE x.clinic_id = t.clinic_id
                                      AND x.original_dispense_txn_id = t.id), 0))
                                 FROM inventory_txn t
                                 JOIN prescription p
                                   ON p.id = t.ref_id AND p.clinic_id = t.clinic_id
                                 /* rx:gom-ca-lich-su: đã giao, kể cả đã đính chính */
                                WHERE t.clinic_id = c.clinic_id
                                  AND p.visit_id = c.visit_id AND c.kind = 'thuoc'
                                  AND t.txn_type = 'DISPENSE'
                                  AND t.ref_type = 'prescription'
                                  AND NOT EXISTS (
                                      SELECT 1 FROM inventory_txn r
                                       WHERE r.txn_type = 'DISPENSE_REVERSAL'
                                         AND r.reverses_txn_id = t.id)), 0)
                       AS thuoc_ve_quay
              FROM payment_cycle c
             WHERE c.clinic_id = $1::uuid AND c.payment_cycle_id = $2::uuid
            """,
            identity.clinic_id,
            payment_cycle_id,
        )
        if lan is None:
            raise NotFoundError("Không tìm thấy lần thu này.")
        da_thu = int(lan["amount"] or 0) if lan["status"] == "PAID" else 0
        da_hoan = int(lan["da_hoan"])
        return {
            "status": lan["status"],
            "kind": lan["kind"],
            "da_thu": da_thu,
            "da_hoan": da_hoan,
            "phai_tra": max(da_thu - da_hoan, 0),
            "co_hoan_cho": bool(lan["co_hoan_cho"]),
            "co_hoa_don_cong_ty": bool(lan["co_hoa_don_cong_ty"]),
            "da_xuat_misa": bool(lan["da_xuat_misa"]),
            "thuoc_ve_quay": Decimal(str(lan["thuoc_ve_quay"])),
        }

    async def hoan_tac(
        self,
        *,
        payment_cycle_id: str,
        ly_do: object,
        identity: StaffIdentity,
        quay: str | None = None,
    ) -> dict[str, Any]:
        """HOÀN TÁC MỘT LẦN THU (Tuyền 01/10/2026) — MỘT nút cho mọi lần thu.

        "Thu nhầm, trả lại ngay": lượt về CHƯA THU, mọi màn đọc lại từ sổ (quầy
        thu hiện lại "chờ thu", check-out thấy còn nợ, báo cáo trừ phiếu huỷ).
        KHÔNG phải đường thứ hai — dùng lại đúng hai lệnh sẵn có:

        * lần thu ĐÃ THU (``PAID``) → ``void_payment`` (huỷ phiếu, giữ vết);
        * lần chuyển khoản CHỜ XÁC MINH → ``huy_cho_xac_minh``.

        Khác HOÀN TIỀN (``hoan_tien_service``): hoàn tiền là khách đã trả ĐÚNG,
        giờ trả lại một phần/toàn bộ — tiền thật đi ra, phiếu thu vẫn đứng.
        Phiếu dịch vụ đã có khoản hoàn thì không hoàn tác được (``void_payment``
        từ chối — trả khách hai lần); xử lý tiếp theo đường hoàn tiền.

        Ai: người có quyền thu đúng loại tiền ấy (cửa của hai lệnh trên — không
        chỉ quản lý). Lý do TUỲ CHỌN (``ly_do_hoan_tac``). Dịch vụ đã bắt đầu
        làm sau khi thu vẫn hoàn tác được — khách thành còn nợ, không khoá.
        Gửi lại cho lần đã hoàn tác → thành công như cũ.
        """
        lan = await self._pool.fetchrow(
            "SELECT visit_id::text AS visit_id, kind, status FROM payment_cycle"
            " WHERE clinic_id = $1::uuid AND payment_cycle_id = $2::uuid",
            identity.clinic_id,
            payment_cycle_id,
        )
        if lan is None:
            raise NotFoundError("Không tìm thấy lần thu này.")
        # Hoàn tác ở quầy nào thì chỉ hoàn tác lần thu của quầy ấy.
        kiem_quay(quay, lan["kind"])
        cau = ly_do_hoan_tac(ly_do)
        if lan["status"] == CHO_XAC_MINH:
            kq = await self.huy_cho_xac_minh(
                payment_cycle_id=payment_cycle_id,
                visit_id=lan["visit_id"],
                kind=lan["kind"],
                reason=cau,
                identity=identity,
            )
        elif lan["status"] in ("PAID", "VOIDED"):
            kq = await self.void_payment(
                payment_cycle_id=payment_cycle_id,
                visit_id=lan["visit_id"],
                kind=lan["kind"],
                reason=cau,
                identity=identity,
            )
        else:  # CANCELLED — lần chờ đã huỷ từ trước
            await self._assert_kind_allowed(lan["kind"], identity, lan["visit_id"])
            kq = {
                "payment_cycle_id": payment_cycle_id,
                "status": lan["status"],
                "da_huy_tu_truoc": True,
            }
        return {**kq, "visit_id": lan["visit_id"], "kind": lan["kind"]}


async def _tu_ghi_no_sau_ve(
    conn: asyncpg.Connection,
    *,
    identity: StaffIdentity,
    visit_id: str,
    ly_do: str,
) -> dict[str, Any] | None:
    """HUỶ PHIẾU SAU KHI KHÁCH ĐÃ VỀ (G4d · D — Tuyền chốt 14/10, cách không
    khoá): dịch vụ đã làm mà phiếu bị huỷ thì khách thành "không nợ, không
    trả". Không chặn lệnh huỷ — máy tự ghi khoản ấy thành nợ CHỜ XỬ LÝ (lý do
    huỷ + người bấm), hiện ở việc tồn / Khách còn nợ; quầy thu lại hoặc miễn
    (thu 0đ, giảm 100%) sau. Lượt còn mở: cổng check-out đã hỏi nợ — không ghi."""
    if (
        await conn.fetchval(
            "SELECT closed_at FROM public.visit"
            " WHERE clinic_id = $1::uuid AND visit_id = $2::uuid",
            identity.clinic_id,
            visit_id,
        )
        is None
    ):
        return None
    from clinicai.services.cong_no_service import ghi_no_trong

    return await ghi_no_trong(
        conn,
        identity=identity,
        visit_id=visit_id,
        ly_do=f"Huỷ phiếu sau khi khách đã về — chờ thu hoặc miễn: {ly_do}"[:500],
        nguon="HUY_PHIEU",
    )


async def _phat_hoan_tac(
    conn: asyncpg.Connection,
    *,
    identity: StaffIdentity,
    visit_id: str,
    cycle_id: str,
    kind: str,
    so_tien: int,
    truoc: str,
    ly_do: str | None,
) -> None:
    """`payment.collection_undone` — CÙNG giao dịch với huỷ phiếu / huỷ lần chờ:
    dòng thời gian của lượt ghi "Hoàn tác lần thu" (ai, lúc nào, bao nhiêu)."""
    await emit_event(
        conn,
        ten="payment.collection_undone",
        clinic_id=identity.clinic_id,
        aggregate_id=cycle_id,
        payload=LanThuDaHoanTac(
            visit_id=visit_id,
            payment_cycle_id=cycle_id,
            kind=kind,
            so_tien=int(so_tien),
            truoc=truoc,
            ly_do=ly_do,
        ),
        boi=nguoi(identity),
        correlation_id=visit_id,
    )


async def _chot_lua_chon(
    conn: asyncpg.Connection, identity: StaffIdentity, inp: SelectionInput
) -> dict[str, Any]:
    """Chốt lựa chọn dịch vụ TRONG giao dịch thu (quầy một hoá đơn, 27/09/2026).

    Cùng hàm ghi với lệnh xác nhận riêng (`ap_lua_chon`): revision, tập chỉ
    định, khoá, "Bắt buộc" — mọi luật giữ nguyên. Lựa chọn không đổi (lễ tân
    đã tick-lưu từng dòng) thì không ghi gì và không cần quyền chọn dịch vụ;
    đổi thì hỏi quyền ấy và lượt phải còn mở (như lệnh xác nhận).

    Ngoại lệ (14/10/2026): lượt "khách về giữa chừng" (INCOMPLETE) mà còn GHI NỢ
    thì khách quay lại trả nợ ở quầy được — UI luôn gửi kèm `chon`, và lượt đã
    đóng không nợ thì check-out đã chặn từ đầu nên chỉ nợ mới dẫn tới đây. Lượt
    INCOMPLETE không nợ vẫn 409 như cũ: không mở rộng quyền sửa lượt đã rời.
    """

    async def _truoc_khi_ghi() -> None:
        if not head_money_grant(identity, "dich_vu", inp.visit_id):
            await doi_quyen(
                conn,
                identity,
                QUYEN_CHON_DICH_VU,
                cau="Bạn không có quyền xác nhận lựa chọn dịch vụ.",
            )
        con_no = await conn.fetchval(
            "SELECT 1 FROM public.cong_no WHERE clinic_id = $1::uuid"
            " AND visit_id = $2::uuid AND trang_thai = 'CHUA_THU' LIMIT 1",
            identity.clinic_id,
            inp.visit_id,
        )
        await khoa_luot(
            conn,
            identity.clinic_id,
            inp.visit_id,
            cho_phep_ve_giua_chung=bool(con_no),
        )

    kq = await ap_lua_chon(conn, identity, inp, truoc_khi_ghi=_truoc_khi_ghi)
    return {
        "changed": kq["changed"],
        "selection_revision": kq["selection_revision"],
        "not_selected_order_ids": kq["not_selected_order_ids"],
    }


async def _khoa_luot_thu(
    conn: asyncpg.Connection, visit_id: str, identity: StaffIdentity
) -> asyncpg.Record | None:
    """Khoá dòng ``visit`` (khoá đầu tiên của mọi lệnh thu) và đọc các mốc cần kiểm.

    "Khám xong" là trạng thái của LƯỢT (moc_kham_xong, review CP4): không INNER
    JOIN lịch hẹn — lượt không có lịch hẹn vẫn thu được. Lịch hẹn nếu có chỉ còn
    là kiểm chéo bệnh nhân. Khoá chỉ `visit`: mốc nằm trên visit, và Postgres
    không cho khoá phía có thể rỗng của LEFT JOIN.
    """
    return await conn.fetchrow(
        f"""
        SELECT
            {kham_xong_sql("v")} AS kham_xong,
            -- Đã có chỉ định chính thức — cùng luật hiện khách ở quầy dịch vụ
            -- (cashier_board_service), để màn và lệnh nói cùng một câu.
            EXISTS (
                SELECT 1 FROM service_order so
                 WHERE so.clinic_id = v.clinic_id AND so.visit_id = v.visit_id
                   AND so.selection_status IS NOT NULL
                   AND so.exec_status NOT IN ('draft', 'cancelled')
            )
            -- Quầy đặt "trả trước k buổi" liệu trình (08/10/2026) cũng là một
            -- khoản dịch vụ thu được ngay.
            OR EXISTS (
                SELECT 1 FROM lieu_trinh_tra_truoc t
                 WHERE t.clinic_id = v.clinic_id AND t.visit_id = v.visit_id
                   AND t.bo_luc IS NULL
            )
            -- Khách mua vật tư ở quầy (kể cả lượt bán lẻ không có bác sĩ).
            OR EXISTS (
                SELECT 1 FROM luot_vat_tu l
                 WHERE l.clinic_id = v.clinic_id AND l.visit_id = v.visit_id
                   AND l.bo_luc IS NULL
            ) AS co_chi_dinh,
            EXISTS (
                SELECT 1 FROM prescription rx
                 WHERE rx.clinic_id = v.clinic_id AND rx.visit_id = v.visit_id
                   AND rx.removed_at IS NULL
            ) AS co_don_thuoc,
            (v.appointment_id IS NULL OR a.id IS NOT NULL) AS hen_khop,
            v.clinic_patient_id,
            EXISTS (
                SELECT 1
                  FROM clinic_membership m
                 WHERE m.staff_id = $3::uuid
                   AND m.clinic_id = v.clinic_id
                   AND m.is_active
            ) AS staff_in_clinic
          FROM visit v
          LEFT JOIN appointment a
            ON a.id = v.appointment_id
           AND a.clinic_id = v.clinic_id
           AND a.clinic_patient_id = v.clinic_patient_id
          JOIN patient p
            ON p.clinic_patient_id = v.clinic_patient_id
           AND p.clinic_id = v.clinic_id
         WHERE v.visit_id = $1::uuid
           AND v.clinic_id = $2::uuid
         FOR UPDATE OF v
        """,  # noqa: S608 — chỉ chèn biểu thức cố định
        visit_id,
        identity.clinic_id,
        identity.staff_id,
    )


def _kiem_luot_thu(
    status_row: asyncpg.Record | None,
    clinic_patient_id: str | None,
    *,
    can_kham_xong: bool = True,
    kind: str = "dich_vu",
) -> str:
    """Các chốt trước khi thu; trả mã bệnh nhân chuẩn của lượt.

    ``can_kham_xong=False`` cho TIỀN DỊCH VỤ (Tuyền chốt 23–24/09/2026): chỉ
    định đi làm ở phòng khác là "đợi quay lại", không phải khám xong — khách
    xuống lễ tân trả tiền dịch vụ ngay lúc phiên bác sĩ còn mở. Chỉ cần lượt
    ĐÃ CÓ chỉ định (chưa có gì ngoài tiền khám thì vẫn đợi khám xong — bác sĩ
    còn có thể chỉ định thêm). TIỀN THUỐC cũng vậy từ 24/09/2026 (nhóm 4): lượt
    đã có đơn là thu được; bác sĩ sửa đơn sau đó thì đi đường đính chính.
    """
    if status_row is None or not status_row["hen_khop"]:
        raise NotFoundError("Không tìm thấy lượt khám để thu tiền")
    if not status_row["staff_in_clinic"]:
        raise ValidationError("Nhân viên thu tiền không thuộc phòng khám này")
    authoritative_patient_id = str(status_row["clinic_patient_id"])
    if clinic_patient_id is not None and clinic_patient_id != authoritative_patient_id:
        raise ValidationError("Lượt khám không thuộc bệnh nhân thanh toán này")
    if not status_row["kham_xong"]:
        if can_kham_xong:
            raise ConflictError("Bác sĩ chưa khám xong lượt này — chưa thể thu tiền")
        if kind == "thuoc" and not status_row["co_don_thuoc"]:
            raise ConflictError(
                "Bác sĩ chưa khám xong lượt này và chưa kê đơn thuốc nào"
                " — chưa thể thu tiền thuốc"
            )
        if kind != "thuoc" and not status_row["co_chi_dinh"]:
            raise ConflictError(
                "Bác sĩ chưa khám xong lượt này và chưa có chỉ định dịch vụ nào"
                " — chưa thể thu tiền"
            )
    return authoritative_patient_id


async def _phat_thuoc_bi_bo(
    conn: asyncpg.Connection,
    *,
    identity: StaffIdentity,
    visit_id: str,
    cycle_id: str,
) -> None:
    """``medicine.declined`` cho từng dòng thuốc khách BỎ / LẤY BỚT ở BẢN CUỐI CÙNG
    THANH TOÁN (Tuyền 24/09/2026). So đơn hiện hành với ảnh chụp hoá đơn của
    chính lần thu này (``payment_bill_line``) — không suy từ trạng thái nào khác.
    Cùng giao dịch với lần thu: tiền nhận ⇔ sự kiện có.
    """
    rows = await conn.fetch(
        """
        -- C19: quầy đặt số khác thì mốc so là SỐ BÁC SĨ KÊ GỐC (so_luong_ke_goc),
        -- không phải số quầy vừa đặt — giảm dưới số kê vẫn là "lấy bớt".
        SELECT r.id::text AS id, r.nguon,
               coalesce(public.so_luong_tu_van_ban(r.so_luong_ke_goc),
                        r.quantity_num) AS quantity_num,
               coalesce(sum(bl.quantity), 0) AS da_thu
          FROM public.prescription r
          LEFT JOIN public.payment_bill_line bl
            ON bl.clinic_id = r.clinic_id AND bl.payment_cycle_id = $3::uuid
           AND bl.source_type = 'prescription' AND bl.source_id = r.id::text
         WHERE r.clinic_id = $1::uuid AND r.visit_id = $2::uuid
           AND r.removed_at IS NULL
         GROUP BY r.id, r.nguon, r.quantity_num, r.so_luong_ke_goc
        """,
        identity.clinic_id,
        visit_id,
        cycle_id,
    )
    for r in rows:
        ke = r["quantity_num"]
        da_thu = Decimal(str(r["da_thu"]))
        # Bỏ hẳn (0) hoặc lấy bớt so với số kê. Số kê không rõ mà vẫn thu thì
        # không có gì để so — bỏ qua.
        if (ke is None and da_thu > 0) or (
            ke is not None and da_thu >= Decimal(str(ke))
        ):
            continue
        await emit_event(
            conn,
            ten="medicine.declined",
            clinic_id=identity.clinic_id,
            aggregate_id=visit_id,
            payload=ThuocBiBo(
                visit_id=visit_id,
                prescription_id=r["id"],
                payment_cycle_id=cycle_id,
                nguon=r["nguon"],
                so_ke=format(Decimal(str(ke)).normalize(), "f")
                if ke is not None
                else None,
                so_mua=format(da_thu.normalize(), "f"),
            ),
            boi=nguoi(identity),
            correlation_id=visit_id,
        )


async def _huy_hinh_chieu_dich_vu(
    conn: asyncpg.Connection,
    *,
    lan: asyncpg.Record,
    visit_id: str,
    identity: StaffIdentity,
    reason: str,
) -> dict[str, Any]:
    """Huỷ một lần thu dịch vụ khi lượt có thể có NHIỀU lần thu PAID (Slice 3).

    ``payment`` chỉ là hình chiếu cho reader cũ. Huỷ lần cũ không được làm mất
    nghĩa các lần PAID khác: hình chiếu chỉ đổi khi nó đang trỏ ĐÚNG lần bị huỷ
    — khi ấy dựng lại từ sổ, trỏ lần PAID còn hợp lệ gần nhất; không còn lần nào
    thì hình chiếu thành VOIDED như trước. Không sửa lịch sử lần thu nào.

    Ai huỷ được: `huy_duoc_phieu_nguoi_khac` (mở full lego 30/09/2026; luật cũ
    15/09: chính người đã thu lần ấy, hoặc Quản lý). Trả thông tin lần bị huỷ
    cho sự kiện ``payment.voided``.
    """
    cycle_id = str(lan["payment_cycle_id"])
    if not (
        huy_duoc_phieu_nguoi_khac(identity)
        or str(lan["confirmed_by"] or "") == identity.staff_id
    ):
        raise SafetyGateError(
            "Chỉ thu ngân đã thu phiếu này (hoặc quản lý) mới huỷ được."
        )
    proj = await conn.fetchrow(
        """
        SELECT id, payment_cycle_id::text AS payment_cycle_id, status
          FROM payment
         WHERE visit_id = $1::uuid AND kind = 'dich_vu' AND clinic_id = $2::uuid
         FOR UPDATE
        """,
        visit_id,
        identity.clinic_id,
    )
    tro_dung = (
        proj is not None
        and proj["payment_cycle_id"] == cycle_id
        and proj["status"] == "PAID"
    )
    if not tro_dung and lan["legacy"]:
        # Lần thu cũ chỉ còn trong sổ sự kiện — như trước, không huỷ từ đây.
        raise ConflictError(
            "Lần thu này không phải phiếu thu hiện hành của lượt — "
            "không huỷ được từ đây."
        )
    if tro_dung:
        assert proj is not None
        thay = await conn.fetchrow(
            """
            SELECT payment_cycle_id, amount, confirmed_by, paid_at, bill_revision
              FROM payment_cycle
             WHERE clinic_id = $1::uuid AND visit_id = $2::uuid
               AND kind = 'dich_vu' AND status = 'PAID'
               AND payment_cycle_id <> $3::uuid
             ORDER BY paid_at DESC, created_at DESC, payment_cycle_id DESC
             LIMIT 1
            """,
            identity.clinic_id,
            visit_id,
            cycle_id,
        )
        if thay is not None:
            await conn.execute(
                """
                UPDATE payment
                   SET payment_cycle_id = $2::uuid, amount = $3, status = 'PAID',
                       paid_by_staff_id = $4::uuid, paid_at = $5,
                       bill_revision = $6, voided_at = NULL,
                       voided_by_staff_id = NULL, void_reason = NULL,
                       updated_at = now()
                 WHERE id = $1::uuid AND clinic_id = $7::uuid
                """,
                proj["id"],
                thay["payment_cycle_id"],
                thay["amount"],
                thay["confirmed_by"],
                thay["paid_at"],
                thay["bill_revision"],
                identity.clinic_id,
            )
        else:
            await conn.execute(
                """
                UPDATE payment
                   SET status = 'VOIDED', voided_at = now(),
                       voided_by_staff_id = $2::uuid, void_reason = $3,
                       updated_at = now()
                 WHERE id = $1::uuid AND clinic_id = $4::uuid
                """,
                proj["id"],
                identity.staff_id,
                reason,
                identity.clinic_id,
            )
    return {
        "id": proj["id"] if proj is not None else cycle_id,
        "amount": int(lan["amount"]),
        "paid_by_staff_id": lan["confirmed_by"],
        "paid_at": lan["paid_at"],
    }


async def _ghi_da_thu(
    conn: asyncpg.Connection,
    *,
    cycle_id: str,
    visit_id: str,
    kind: str,
    amount: int,
    bill_revision: str | None,
    patient_id: str,
    identity: StaffIdentity,
    method: str | None,
    reference: str | None,
    mien_phi: bool = False,
) -> str:
    """Hình chiếu "khoản hiện đã thu" (`payment`) + POS outbox + sự kiện.

    Dùng cho thu tiền mặt và cho xác minh chuyển khoản/QR. `payment_cycle_id`
    là CHÍNH lần thu — không sinh mã mới ngầm như bản cũ.
    """
    payment = await conn.fetchrow(
        """
        INSERT INTO payment (
            clinic_id, visit_id, clinic_patient_id, kind, status,
            amount, paid_by_staff_id, paid_at, updated_at, bill_revision,
            payment_cycle_id
        )
        VALUES ($6::uuid, $1::uuid, $2::uuid, $3, 'PAID', $4, $5::uuid,
                now(), now(), $7, $8::uuid)
        ON CONFLICT (visit_id, kind) DO UPDATE SET
            clinic_patient_id = EXCLUDED.clinic_patient_id,
            amount            = EXCLUDED.amount,
            status            = 'PAID',
            paid_by_staff_id  = EXCLUDED.paid_by_staff_id,
            paid_at           = now(),
            payment_cycle_id  = EXCLUDED.payment_cycle_id,
            voided_at          = NULL,
            voided_by_staff_id = NULL,
            void_reason        = NULL,
            bill_revision      = EXCLUDED.bill_revision,
            updated_at        = now()
        -- dich_vu thu được NHIỀU lần (Slice 3): hình chiếu trỏ lần thu PAID mới
        -- nhất để reader cũ còn sống; sự thật tài chính là payment_cycle +
        -- payment_bill_line, không phải dòng này. thuoc giữ luật cũ.
        WHERE payment.clinic_id = EXCLUDED.clinic_id
          AND (payment.status = 'VOIDED' OR EXCLUDED.kind = 'dich_vu')
        RETURNING id, payment_cycle_id
        """,
        visit_id,
        patient_id,
        kind,
        amount,
        identity.staff_id,
        identity.clinic_id,
        bill_revision,
        cycle_id,
    )
    if payment is None:
        # A concurrent collector inserted the same unique (visit, kind) after
        # our SELECT. Never overwrite it.
        raise ConflictError("Khoản thanh toán vừa được người khác ghi, hãy tải lại")
    payment_id = str(payment["id"])
    await conn.execute(
        "UPDATE payment_cycle SET payment_id = $2::uuid"
        " WHERE payment_cycle_id = $1::uuid AND payment_id IS NULL",
        cycle_id,
        payment_id,
    )
    # Transactional outbox (ADR-0010): queued with the payment, so the push
    # cannot be lost, and pushed later, so an external POS being down cannot
    # fail the cashier. No adapter is imported here — this is an INSERT.
    # 0đ miễn phí (13/10/2026): KHÔNG gửi POS invoice — không có tiền thật.
    if not mien_phi:
        await pos_outbox.enqueue(
            conn,
            kind=pos_outbox.INVOICE,
            subject_id=cycle_id,
            payload={
                "clinic_reference": cycle_id,
                "payment_id": payment_id,
                "kind": kind,
                "total_amount": amount,
                "paid_at": datetime.now(timezone.utc),
                "patient_reference": patient_id,
                "visit_id": visit_id,
            },
            clinic_id=identity.clinic_id,
        )
    # Sự kiện CHUẨN khi tiền thật sự đã nhận (CHECKPOINT §6): tiền mặt thu
    # xong, hoặc chuyển khoản/QR xác minh xong. Trước 22/09/2026 tên là
    # "payment.recorded" — lịch sử cũ giữ nguyên, không viết lại.
    if kind == "thuoc":
        # Sổ sự kiện mới (dòng thời gian). Tiền dịch vụ phát riêng sau khi ảnh
        # chụp hoá đơn đã ghi (`_phat_da_thu_dich_vu`).
        await emit_event(
            conn,
            ten="payment.medicine_collected",
            clinic_id=identity.clinic_id,
            aggregate_id=cycle_id,
            payload=TienThuocDaThu(
                visit_id=visit_id,
                payment_cycle_id=cycle_id,
                so_tien=int(amount),
                phuong_thuc=method or "CASH",
            ),
            boi=nguoi(identity),
            correlation_id=visit_id,
        )
        # V8 (30/09/2026): lượt BÁN LẺ (khách chỉ mua thuốc) thu xong là xong —
        # tự đóng lượt trong CÙNG giao dịch. Lượt khám thường: không làm gì.
        await dong_luot_ban_le(conn, identity=identity, visit_id=visit_id)
    await _log_payment_event(
        conn,
        event_type="payment.confirmed",
        payment_id=payment_id,
        payment_cycle_id=cycle_id,
        visit_id=visit_id,
        kind=kind,
        amount=amount,
        identity=identity,
        method=method,
        reference=reference,
    )
    return payment_id


async def _dong_da_dinh_chinh(
    conn: asyncpg.Connection, clinic_id: str, phan_lo: list[PhanLo]
) -> list[str]:
    """Phân lô của lần thu mà dòng đơn đã được bác sĩ đính chính (lịch sử)."""
    if not phan_lo:
        return []
    rows = await conn.fetch(
        """
        SELECT drug_name_raw FROM public.prescription
         WHERE clinic_id = $1::uuid AND id = ANY($2::uuid[])
           AND removed_at IS NOT NULL
         ORDER BY id
        """,
        clinic_id,
        sorted({p.prescription_id for p in phan_lo}),
    )
    return [
        f"“{r['drug_name_raw']}” đã được bác sĩ đính chính — không ghi bán"
        for r in rows
    ]


async def _can_theo_anh_chup(
    conn: asyncpg.Connection, *, clinic_id: str, cycle_id: str
) -> dict[str, Any]:
    """Số phải có lô của lần thu, theo ẢNH CHỤP hoá đơn của chính nó."""
    dong = await conn.fetch(
        """
        SELECT source_id, name_snapshot, quantity FROM public.payment_bill_line
         WHERE clinic_id = $1::uuid AND payment_cycle_id = $2::uuid
           AND source_type = 'prescription'
        """,
        clinic_id,
        cycle_id,
    )
    return await can_theo_hoa_don(
        conn,
        clinic_id=clinic_id,
        dong=[
            (str(r["source_id"]), r["name_snapshot"], Decimal(str(r["quantity"])))
            for r in dong
        ],
    )


async def _tai_khoan_nhan(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    visit_id: str,
    phan_ghi: Sequence[PhanThu],
) -> str | None:
    """Tài khoản nhận phần chuyển khoản của lần thu sắp ghi (31/10/2026); không có
    phần chuyển khoản → None. Chọn / kiểm ở ``tai_khoan_nhan_service``."""
    if not any(p.hinh_thuc == CHUYEN_KHOAN for p in phan_ghi):
        return None
    return await chon_cho_lan_thu(
        conn,
        clinic_id=identity.clinic_id,
        visit_id=visit_id,
        chon=tai_khoan_chon(phan_ghi),
    )


async def _ghi_phan(
    conn: asyncpg.Connection,
    clinic_id: str,
    cycle_id: str,
    phan: Sequence[PhanThu],
) -> None:
    """Các phần theo hình thức của lần thu vừa tạo (01/10/2026) — chỉ thêm.
    Tổng = amount ép ở Postgres lúc COMMIT (trigger hoãn)."""
    await conn.executemany(
        """
        INSERT INTO public.payment_cycle_phan
            (clinic_id, cycle_id, hinh_thuc, so_tien, khach_dua)
        VALUES ($1::uuid, $2::uuid, $3, $4, $5)
        """,
        [(clinic_id, cycle_id, p.hinh_thuc, p.so_tien, p.khach_dua) for p in phan],
    )


async def _ghi_anh_hoa_don(
    conn: asyncpg.Connection,
    *,
    clinic_id: str,
    payment_id: str | None,
    payment_cycle_id: str,
    hoa_don: HoaDon,
    discount_amount: int = 0,
) -> None:
    """Ảnh chụp từng dòng hoá đơn của LẦN THU này (C4) — chỉ thêm, bất biến."""
    phan_giam = phan_bo_giam(hoa_don.dong, discount_amount)
    await conn.executemany(
        """
        INSERT INTO public.payment_bill_line (
            clinic_id, payment_id, payment_cycle_id, visit_id, kind,
            source_type, source_id, name_snapshot, quantity, unit,
            unit_price, line_total, billing_owner, drug_catalog_id,
            discount_allocated, he_so
        )
        VALUES ($1::uuid, $2::uuid, $3::uuid, $4::uuid, $5, $6, $7, $8, $9, $10,
                $11, $12, $13, $14::uuid, $15, $16)
        """,
        [
            (
                clinic_id,
                payment_id,
                payment_cycle_id,
                hoa_don.visit_id,
                hoa_don.kind,
                d.source_type,
                d.source_id,
                d.ten,
                d.so_luong,
                d.don_vi,
                # Chưa biết giá là NULL, không phải 0đ (review CP1 #5).
                d.don_gia,
                # SAU giảm: mọi chỗ cộng line_total làm "đã thu" tự đúng.
                (d.thanh_tien - phan_giam[i]) if d.thanh_tien is not None else None,
                d.ben_thu,
                d.drug_catalog_id,
                phan_giam[i],
                d.he_so,
            )
            for i, d in enumerate(hoa_don.dong)
        ],
    )


async def _phat_da_thu_dich_vu(
    conn: asyncpg.Connection,
    *,
    cycle_id: str,
    visit_id: str,
    amount: int,
    method: str,
    identity: StaffIdentity,
) -> None:
    """`payment.service_collected` vào sổ sự kiện — CÙNG giao dịch với lần thu.

    Gọi SAU khi ảnh chụp hoá đơn đã ghi (các dòng `payment_bill_line`), để sự
    kiện kể đúng lần thu này phủ những chỉ định nào. Khối Hành trình nghe nó để
    xếp phòng (dây H4); dòng thời gian ghi "đã thu".
    """
    order_ids = [
        str(r["source_id"])
        for r in await conn.fetch(
            "SELECT source_id FROM payment_bill_line"
            " WHERE clinic_id = $1::uuid AND payment_cycle_id = $2::uuid"
            "   AND source_type = 'service_order' AND billing_owner = 'CLINIC'"
            " ORDER BY source_id",
            identity.clinic_id,
            cycle_id,
        )
    ]
    await emit_event(
        conn,
        ten="payment.service_collected",
        clinic_id=identity.clinic_id,
        aggregate_id=cycle_id,
        payload=TienDichVuDaThu(
            visit_id=visit_id,
            payment_cycle_id=cycle_id,
            so_tien=int(amount),
            phuong_thuc=method,
            order_ids=order_ids,
        ),
        boi=nguoi(identity),
        correlation_id=visit_id,
    )


async def _log_payment_event(
    conn: asyncpg.Connection,
    *,
    event_type: str,
    payment_id: str,
    payment_cycle_id: str,
    visit_id: str,
    kind: str,
    amount: int | None,
    identity: StaffIdentity,
    void_reason: str | None = None,
    original_paid_by_staff_id: str | None = None,
    original_paid_at: object | None = None,
    method: str | None = None,
    reference: str | None = None,
    note: str | None = None,
) -> None:
    """Append a non-PHI financial audit event in the payment transaction."""
    await conn.execute(
        """
        INSERT INTO event_log (
            clinic_id, event_type, aggregate_type, aggregate_id, payload,
            metadata, source, event_published
        )
        VALUES ($6::uuid, $1, 'payment', $2::uuid, $3, $4, $5, FALSE)
        """,
        event_type,
        payment_id,
        json.dumps(
            {
                "payment_id": payment_id,
                "payment_cycle_id": payment_cycle_id,
                "visit_id": visit_id,
                "kind": kind,
                "amount": amount,
                "void_reason": void_reason,
                "method": method,
                "reference": reference,
                "note": note,
                "original_paid_by_staff_id": original_paid_by_staff_id,
                "original_paid_at": (
                    original_paid_at.isoformat()
                    if isinstance(original_paid_at, datetime)
                    else original_paid_at
                ),
            }
        ),
        json.dumps(
            {
                "clinic_role": identity.role.value,
                # Vai tài khoản gốc (vai dùng có thể khác).
                "vai_tai_khoan": identity.vai_goc.value,
                "clinic_staff_id": identity.staff_id,
                "actor_auth_user_id": identity.auth_user_id,
            }
        ),
        f"api:{event_type.replace('.', '-')}",
        identity.clinic_id,
    )
