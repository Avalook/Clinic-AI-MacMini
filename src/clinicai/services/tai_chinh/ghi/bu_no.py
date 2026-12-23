"""Bù nợ cùng lượt trước, còn dư mới vào ví (Tuyền chốt 22/12/2026).

Khách trả thiếu một hoá đơn rồi bỏ một món đã trả đủ: tiền món bỏ là tiền thừa, mà
món còn lại vẫn thiếu. Để nguyên thì quầy thấy "ví 180k" và "còn nợ 205k" cùng lúc,
dễ đưa tiền mặt cho người đang nợ.

Máy lập ngay một lần thu ``VI`` trả nốt phần thiếu — đúng đường "Trả bằng ví" sẵn
có, nên doanh thu, dòng tiền (0 đồng), sổ nghĩa vụ không cần luật riêng. Dấu nhận
biết: ``bill_revision = DAU_BU_NO``.

Hoàn tác: việc nào kéo tiền thừa về dòng cũ (đặt lại chỉ định, tick lại dịch vụ khám,
huỷ phiếu gốc) mà ví thành âm thì ``nha_bu_no`` huỷ các lần bù của lượt, mới nhất
trước, rồi bù lại phần còn bù được. Đã có lần trả nốt sau nó thì 409 như mọi phiếu.
"""

from __future__ import annotations

import dataclasses
import uuid
from typing import TYPE_CHECKING

import asyncpg

from clinicai.api.exceptions import ConflictError
from clinicai.api.identity import StaffIdentity
from clinicai.events.catalogue import TienDichVuDaThu
from clinicai.events.emit import emit_event, nguoi
from clinicai.services.phan_thu import TRA_VI
from clinicai.services.tai_chinh.ghi.khach_khong_lam import (
    chan_vi_am_cua_luot,
    khach_cua_luot,
)
from clinicai.services.tien_thua_service import (
    DAU_BU_NO,
    da_bu_cua_cac_luot,
    dong_tien_thua,
    gom_theo_hinh_thuc,
)

# ``payment_service``, ``bill_service``, ``vi`` nạp trong hàm: chúng gọi tệp này.
if TYPE_CHECKING:
    from clinicai.services.bill_service import HoaDon

LY_DO_NHA = "Tiền thừa đã dùng lại — bỏ phần bù nợ"


async def bu_no_cung_luot(
    conn: asyncpg.Connection, identity: StaffIdentity, visit_id: str
) -> int:
    """Lấy tiền thừa của lượt trả phần khách còn thiếu của CHÍNH lượt ấy; trả số vừa
    bù (0 = không có gì để bù). Gọi trong giao dịch, sau khi đã khoá lượt."""
    from clinicai.services.bill_service import hoa_don_con_no
    from clinicai.services.tai_chinh.nghia_vu import khoa_khach
    from clinicai.services.tai_chinh.thu_mot_phan import con_thieu_theo_nguon
    from clinicai.services.tai_chinh.vi import vi_kha_dung

    cid = identity.clinic_id
    if not await con_thieu_theo_nguon(conn, cid, [visit_id]):
        return 0
    khach = await khach_cua_luot(conn, cid, visit_id)
    if khach is None:
        return 0
    await khoa_khach(conn, cid, khach)
    dong = (await dong_tien_thua(conn, cid, [visit_id])).get(visit_id, [])
    thua = sum(int(d["so_tien"]) for d in dong)
    if thua <= 0:
        return 0
    # Hoá đơn còn phải thu đã trừ nợ quản lý xoá — không bù khoản đã xoá.
    hd = await hoa_don_con_no(conn, clinic_id=cid, visit_id=visit_id)
    thieu = [d for d in hd.dong if d.tra_cho is not None]
    # Phiếu gốc còn chờ xác minh chuyển khoản thì chưa bù: nó có thể bị huỷ.
    cho = await _phieu_goc_cho_xac_minh(conn, cid, [str(d.tra_cho) for d in thieu])
    hd = dataclasses.replace(hd, dong=[d for d in thieu if str(d.tra_cho) not in cho])
    bu = min(hd.tong, thua, await vi_kha_dung(conn, cid, khach))
    if bu <= 0:
        return 0
    await _ghi_lan_bu(conn, identity, khach, hd, bu)
    return bu


async def _phieu_goc_cho_xac_minh(
    conn: asyncpg.Connection, cid: str, line_ids: list[str]
) -> set[str]:
    rows = await conn.fetch(
        "SELECT bl.id::text AS id FROM public.payment_bill_line bl"
        "  JOIN public.payment_cycle c ON c.clinic_id = bl.clinic_id"
        "   AND c.payment_cycle_id = bl.payment_cycle_id"
        " WHERE bl.clinic_id = $1::uuid AND bl.id::text = ANY($2::text[])"
        "   AND c.status = 'PENDING_VERIFICATION'",
        cid,
        line_ids,
    )
    return {r["id"] for r in rows}


async def _ghi_lan_bu(
    conn: asyncpg.Connection, identity: StaffIdentity, khach: str, hd: HoaDon, bu: int
) -> None:
    """Lần thu ``VI`` đã thu + dòng trả nốt + sự kiện — như thu ngân bấm "Ví"."""
    from clinicai.services.payment_service import _ghi_anh_hoa_don, _ghi_da_thu

    cycle_id, con_no = str(uuid.uuid4()), hd.tong - bu
    await conn.execute(
        """
        INSERT INTO public.payment_cycle (
            payment_cycle_id, clinic_id, visit_id, kind, amount, bill_revision,
            method, status, created_by, paid_at, confirmed_by, con_no)
        VALUES ($1::uuid, $2::uuid, $3::uuid, 'dich_vu', $4, $5, $6, 'PAID',
                $7::uuid, now(), $7::uuid, $8)
        """,
        cycle_id,
        identity.clinic_id,
        hd.visit_id,
        bu,
        DAU_BU_NO,
        TRA_VI,
        identity.staff_id,
        con_no,
    )
    await _ghi_da_thu(
        conn,
        cycle_id=cycle_id,
        visit_id=hd.visit_id,
        kind="dich_vu",
        amount=bu,
        patient_id=khach,
        identity=identity,
        method=TRA_VI,
        reference=None,
        mien_phi=True,  # không có tiền thật: không gửi POS
    )
    await _ghi_anh_hoa_don(
        conn,
        clinic_id=identity.clinic_id,
        payment_cycle_id=cycle_id,
        hoa_don=hd,
        con_no=con_no,
    )
    await emit_event(
        conn,
        ten="payment.service_collected",
        clinic_id=identity.clinic_id,
        aggregate_id=cycle_id,
        payload=TienDichVuDaThu(
            visit_id=hd.visit_id,
            payment_cycle_id=cycle_id,
            so_tien=bu,
            phuong_thuc=TRA_VI,
            order_ids=[],  # trả nốt: không phủ chỉ định mới nào, không xếp phòng
        ),
        boi=nguoi(identity),
        correlation_id=hd.visit_id,
    )


async def nha_bu_no(
    conn: asyncpg.Connection, identity: StaffIdentity, visit_id: str
) -> None:
    """Gọi SAU khi một việc đã kéo tiền thừa của lượt đi (cùng giao dịch): ví âm, hoặc
    lượt không còn đủ tiền thừa cho số đã bù (ví còn dương nhờ tiền lượt khác), thì
    huỷ các lần bù của lượt cho tới khi khớp; ví vẫn âm → 409, cả lệnh huỷ."""
    from clinicai.services.tai_chinh.nghia_vu import khoa_khach
    from clinicai.services.tai_chinh.vi import vi_kha_dung

    cid = identity.clinic_id
    lan = await conn.fetch(
        "SELECT payment_cycle_id::text AS id, amount FROM public.payment_cycle"
        " WHERE clinic_id = $1::uuid AND visit_id = $2::uuid AND status = 'PAID'"
        "   AND method = $3 AND bill_revision = $4"
        # Hai lần bù cùng giao dịch thì trùng giờ: lần không ai trả nốt sau nó trước.
        " ORDER BY created_at DESC, con_no",
        cid,
        visit_id,
        TRA_VI,
        DAU_BU_NO,
    )
    khach = await khach_cua_luot(conn, cid, visit_id) if lan else None
    da_nha = False
    if khach is not None:
        await khoa_khach(conn, cid, khach)
        for r in lan:
            am = await vi_kha_dung(conn, cid, khach) < 0
            if not am and not await _bu_qua_tien_thua(conn, cid, visit_id):
                break
            try:
                await _huy_lan_bu(conn, identity, visit_id, r["id"], int(r["amount"]))
            except ConflictError:
                # Lần bù đã có lần trả nốt sau nó. Ví không âm thì để nguyên, đừng
                # chặn việc người dùng đang làm.
                if am:
                    raise
                break
            da_nha = True
    await chan_vi_am_cua_luot(conn, cid, visit_id)
    if da_nha:
        await bu_no_cung_luot(conn, identity, visit_id)


async def _bu_qua_tien_thua(conn: asyncpg.Connection, cid: str, visit_id: str) -> bool:
    """Số đã bù của lượt đang lớn hơn tiền thừa lượt còn giữ?"""
    da_bu = (await da_bu_cua_cac_luot(conn, cid, [visit_id])).get(visit_id, 0)
    dong = (await dong_tien_thua(conn, cid, [visit_id], tru_bu=False)).get(visit_id, [])
    return da_bu > sum(int(d["so_tien"]) for d in dong)


async def _huy_lan_bu(
    conn: asyncpg.Connection,
    identity: StaffIdentity,
    visit_id: str,
    cycle_id: str,
    so_tien: int,
) -> None:
    from clinicai.services.payment_service import _log_payment_event
    from clinicai.services.tai_chinh.ghi.hoan_tac_thu import phat_su_kien_hoan_tac
    from clinicai.services.tai_chinh.thu_mot_phan import chan_da_tra_not

    await chan_da_tra_not(conn, identity.clinic_id, cycle_id, "dich_vu")
    await conn.execute(
        "UPDATE public.payment_cycle SET status = 'VOIDED', closed_at = now(),"
        " closed_by = $3::uuid, close_reason = $4"
        " WHERE clinic_id = $1::uuid AND payment_cycle_id = $2::uuid"
        "   AND status = 'PAID'",
        identity.clinic_id,
        cycle_id,
        identity.staff_id,
        LY_DO_NHA,
    )
    await _log_payment_event(
        conn,
        event_type="payment.voided",
        payment_id=cycle_id,
        payment_cycle_id=cycle_id,
        visit_id=visit_id,
        kind="dich_vu",
        amount=so_tien,
        identity=identity,
        void_reason=LY_DO_NHA,
        method=TRA_VI,
    )
    await phat_su_kien_hoan_tac(
        conn,
        identity=identity,
        visit_id=visit_id,
        cycle_id=cycle_id,
        kind="dich_vu",
        so_tien=so_tien,
        truoc="PAID",
        ly_do=LY_DO_NHA,
    )


async def sau_khi_bo(
    conn: asyncpg.Connection, identity: StaffIdentity, visit_id: str, thua: int
) -> dict[str, int | str | dict[str, int] | None]:
    """Phần tiền trong câu trả lời của lệnh bỏ chỉ định: ``bu_no`` đã trừ vào khoản
    thiếu của lượt, ``tien_thua`` còn vào ví, ``hoan_duoc`` {hình thức: tiền} mà nút
    Hoàn sẽ hoàn (CẢ tiền thừa cũ của lượt, không chỉ món vừa bỏ, nhưng không quá ví
    còn), ``dang_thua`` màn gửi kèm lệnh hoàn, và vì sao người này không hoàn được."""
    from clinicai.services.tai_chinh.doc.hoan_duoc import dong_hoan_duoc
    from clinicai.services.tai_chinh.ghi.hoan_phieu_cu import ly_do_khong_hoan

    bu = await bu_no_cung_luot(conn, identity, visit_id) if thua > 0 else 0
    con = max(thua - bu, 0)
    dong, dang_thua = (
        await dong_hoan_duoc(conn, identity.clinic_id, visit_id) if con else ([], 0)
    )
    return {
        "tien_thua": con,
        "bu_no": bu,
        "hoan_duoc": gom_theo_hinh_thuc(dong),
        "dang_thua": dang_thua,
        "ly_do_khong_hoan": ly_do_khong_hoan(
            identity, any(d["phieu_cu"] for d in dong)
        ),
    }


__all__ = ["bu_no_cung_luot", "nha_bu_no", "sau_khi_bo"]
