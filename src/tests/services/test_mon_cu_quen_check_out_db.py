"""Khách bỏ về khi còn đang chờ ở phòng, không ai check-out (Tuyền 22/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_mon_cu_quen_check_out_db.py

Ca thật: khách trả đủ hai món, làm một món rồi về, phòng khám không biết. Chỗ chờ
phòng của món kia còn "đang chờ" ở lượt cũ, nên lần sau khách đến bàn khám không
nhắc gì — tiền đã thu mà món bị quên.
"""

from __future__ import annotations

import uuid
from typing import Any

import asyncpg
import pytest

from clinicai.services import chi_dinh_cu_service
from clinicai.services.checkout_service import CheckoutService
from clinicai.services.hoan_tac_service import HoanTacService
from clinicai.services.lenh_kham_core import LuotKhamConflictError
from clinicai.services.luot_kham_doc import BangLuotKham
from clinicai.services.luot_kham_service import LuotKhamService
from clinicai.services.nhan_tai_phong import dem_theo_phong
from clinicai.services.service_execution_service import ServiceExecutionService
from clinicai.services.service_routing_service import ServiceRoutingService
from tests.chay_nguoi_dua_tin import chay_hanh_trinh
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_thu_tien_xep_phong_mang_sang_db import (
    _benh_nhan,
    _check_in,
    _chon,
    _don,
    _dung,
    _kham_va_chi_dinh,
    _khoa,
    _lui_ngay,
    _phong,
    _su_kien,
    _thu,
)

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

_SONG = "('blocked', 'waiting', 'called', 'serving')"


async def _hang_song(pool: asyncpg.Pool, order: str) -> list[str]:  # noqa: F811
    return [
        r["visit_id"]
        for r in await pool.fetch(
            "SELECT visit_id::text FROM queue_entry WHERE ref_id = $1::uuid"
            f" AND reason = 'SERVICE' AND status IN {_SONG}",
            order,
        )
    ]


async def _nhac(pool: asyncpg.Pool, visit: str) -> list[str]:  # noqa: F811
    async with pool.acquire() as conn:
        ds = await chi_dinh_cu_service.danh_sach(conn, clinic_id=CLINIC, visit_id=visit)
    return [d["order_id"] for d in ds]


async def _lui_xep_phong(pool: asyncpg.Pool, order: str) -> None:  # noqa: F811
    """Phòng được xếp từ tuần trước (chỗ chờ + mốc xếp phòng của chỉ định)."""
    await pool.execute(
        "UPDATE queue_entry SET created_at = created_at - interval '7 days'"
        " WHERE ref_id = $1::uuid",
        order,
    )
    await pool.execute(
        "UPDATE service_order SET assigned_at = assigned_at - interval '7 days'"
        " WHERE id = $1::uuid",
        order,
    )


async def _phong_thay(
    pool: asyncpg.Pool,  # noqa: F811
    ca: Any,
    visit: str,
    phong: str,
) -> tuple[bool, int]:
    """(khách có trên màn hàng chờ của phòng?, số đang chờ trên nút phòng)."""
    bang = await BangLuotKham(pool).hang_cho(identity=ca.dd, room_id=phong)
    async with pool.acquire() as conn:
        dem = await dem_theo_phong(conn, CLINIC, bat=False)
    ds = [d["visit_id"] for k in bang.values() if isinstance(k, list) for d in k]
    return visit in ds, dem.get(phong, {}).get("dang_cho") or 0


async def test_doi_phong_hom_nay_cho_mon_xep_tu_hom_truoc_thi_phong_moi_thay_khach(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    """Món đã trả và đã xếp phòng từ tuần trước, khách về không check-out. Hôm nay
    quầy đổi sang phòng khác: máy sửa chỗ chờ tại chỗ, giữ nguyên ngày cũ — phòng
    mới vẫn phải thấy khách. Chưa ai đổi phòng thì chỗ bỏ quên ấy không hiện."""
    ca = await _dung(pool)
    cu = await _check_in(pool, ca, await _benh_nhan(pool, ca), ca.loai_kham)
    _con, order = await _kham_va_chi_dinh(pool, ca, cu)
    await _chon(pool, ca, cu, [order])
    await _thu(pool, cu, ca.thu_ngan)
    await chay_hanh_trinh(pool)
    await _lui_ngay(pool, cu)
    await _lui_xep_phong(pool, order)
    don = await _don(pool, order)
    assert (await _phong_thay(pool, ca, cu, don["room_id"]))[0] is False

    async with pool.acquire() as conn:
        phong_moi = await _phong(conn, ca.loc, uuid.uuid4().hex[:6])
    await ServiceRoutingService(pool).assign(
        order_id=order,
        room_id=phong_moi,
        expected_routing_revision=int(don["routing_revision"]),
        reason_code="MANUAL_CORRECTION",
        identity=ca.le_tan,
        idempotency_key=_khoa(),
    )
    assert await _phong_thay(pool, ca, cu, phong_moi) == (True, 1)
    assert (await _phong_thay(pool, ca, cu, don["room_id"]))[0] is False


async def test_quay_chon_lai_dung_phong_cu_thi_phong_thay_khach(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    """Món xếp phòng từ tuần trước, hôm nay quầy chọn lại ĐÚNG phòng ấy: phòng phải
    thấy khách như khi đổi phòng. Chọn lại không phải đổi phòng: số phiên bản xếp
    phòng và sổ sự kiện giữ nguyên; hôm nay chọn thêm lần nữa không đổi gì."""
    ca = await _dung(pool)
    cu = await _check_in(pool, ca, await _benh_nhan(pool, ca), ca.loai_kham)
    _con, order = await _kham_va_chi_dinh(pool, ca, cu)
    await _chon(pool, ca, cu, [order])
    await _thu(pool, cu, ca.thu_ngan)
    await chay_hanh_trinh(pool)
    await _lui_ngay(pool, cu)
    await _lui_xep_phong(pool, order)
    don = await _don(pool, order)
    assert (await _phong_thay(pool, ca, cu, don["room_id"]))[0] is False

    async def chon_lai() -> asyncpg.Record:
        await ServiceRoutingService(pool).assign(
            order_id=order,
            room_id=don["room_id"],
            expected_routing_revision=int(don["routing_revision"]),
            reason_code="MANUAL_CORRECTION",
            identity=ca.le_tan,
            idempotency_key=_khoa(),
        )
        assert (await _phong_thay(pool, ca, cu, don["room_id"]))[0] is True
        return await pool.fetchrow(
            "SELECT o.assigned_at, o.version, q.version AS cho"
            "  FROM service_order o JOIN queue_entry q ON q.ref_id = o.id"
            f" WHERE o.id = $1::uuid AND q.status IN {_SONG}",
            order,
        )

    lan_dau = await chon_lai()
    assert await chon_lai() == lan_dau
    sau = await _don(pool, order)
    assert sau["routing_revision"] == don["routing_revision"]
    assert len(await _su_kien(pool, "service.routed", order)) == 1


@pytest.mark.parametrize("vi_sao_dong", ["cho_da_huy", "luot_da_check_out"])
async def test_chon_lai_dung_phong_ma_cho_cu_da_dong_thi_co_cho_moi(
    pool: asyncpg.Pool,  # noqa: F811
    vi_sao_dong: str,
) -> None:
    """Chỗ chờ cũ không còn thì không có gì để làm mới: máy phải xếp như mới, không
    được trả "ok" trong khi phòng không thấy khách."""
    ca = await _dung(pool)
    cu = await _check_in(pool, ca, await _benh_nhan(pool, ca), ca.loai_kham)
    con, order = await _kham_va_chi_dinh(pool, ca, cu)
    await LuotKhamService(pool).kham_xong(consultation_id=con, identity=ca.bac_si)
    await _chon(pool, ca, cu, [order])
    await _thu(pool, cu, ca.thu_ngan)
    await chay_hanh_trinh(pool)
    if vi_sao_dong == "luot_da_check_out":
        await CheckoutService(pool).close(
            identity=ca.le_tan, visit_id=cu, override_reason="Khách hẹn hôm khác làm"
        )
    else:
        await pool.execute(
            "UPDATE queue_entry SET status = 'cancelled' WHERE ref_id = $1::uuid", order
        )
    await _lui_ngay(pool, cu)
    await _lui_xep_phong(pool, order)
    don = await _don(pool, order)
    assert await _hang_song(pool, order) == []

    kq = await ServiceRoutingService(pool).assign(
        order_id=order,
        room_id=don["room_id"],
        expected_routing_revision=int(don["routing_revision"]),
        reason_code="MANUAL_CORRECTION",
        identity=ca.le_tan,
        idempotency_key=_khoa(),
    )
    assert kq["queue_status"] == "waiting"
    assert await _hang_song(pool, order) == [cu]
    assert (await _phong_thay(pool, ca, cu, don["room_id"]))[0] is True


async def _da_check_out_roi_chon_phong(
    pool: asyncpg.Pool,  # noqa: F811
    noi: str,
) -> tuple[Any, str, str, str]:
    """Khách có món đang chờ phòng thì check-out; sau đó có người chọn phòng cho món
    ấy (đúng phòng cũ / phòng khác). Trả (ca, lượt, chỉ định, phòng vừa chọn)."""
    ca = await _dung(pool)
    cu = await _check_in(pool, ca, await _benh_nhan(pool, ca), ca.loai_kham)
    con, order = await _kham_va_chi_dinh(pool, ca, cu)
    await LuotKhamService(pool).kham_xong(consultation_id=con, identity=ca.bac_si)
    await _chon(pool, ca, cu, [order])
    await _thu(pool, cu, ca.thu_ngan)
    await chay_hanh_trinh(pool)
    await CheckoutService(pool).close(
        identity=ca.le_tan, visit_id=cu, override_reason="Check-out nhầm"
    )
    don = await _don(pool, order)
    phong = don["room_id"]
    if noi == "phong_khac":
        async with pool.acquire() as conn:
            phong = await _phong(conn, ca.loc, uuid.uuid4().hex[:6])
    await ServiceRoutingService(pool).assign(
        order_id=order,
        room_id=phong,
        expected_routing_revision=int(don["routing_revision"]),
        reason_code="MANUAL_CORRECTION",
        identity=ca.le_tan,
        idempotency_key=_khoa(),
    )
    return ca, cu, order, phong


@pytest.mark.parametrize("noi", ["dung_phong_cu", "phong_khac"])
async def test_da_check_out_chon_phong_roi_van_mo_lai_luot_duoc(
    pool: asyncpg.Pool,  # noqa: F811
    noi: str,
) -> None:
    """Món đã có chỗ chờ mới thì mở lại lượt không dựng lại chỗ chờ cũ: hai chỗ chờ
    sống cho một món là máy báo trùng và lượt không mở được. Đóng rồi mở lại lần nữa
    (nay có hai chỗ đã đóng) cũng chỉ một chỗ chờ, ở phòng chọn sau cùng."""
    ca, cu, order, phong = await _da_check_out_roi_chon_phong(pool, noi)

    async def mo_lai() -> None:
        kq = await HoanTacService(pool).mo_lai_luot(visit_id=cu, identity=ca.le_tan)
        assert kq["ok"] is True and "already" not in kq
        assert await pool.fetchval(
            "SELECT closed_at IS NULL FROM visit WHERE visit_id = $1::uuid", cu
        )
        assert await _hang_song(pool, order) == [cu]
        assert (await _phong_thay(pool, ca, cu, phong))[0] is True

    await mo_lai()
    await CheckoutService(pool).close(
        identity=ca.le_tan, visit_id=cu, override_reason="Check-out nhầm lần nữa"
    )
    assert await _hang_song(pool, order) == []
    await mo_lai()


async def test_da_check_out_mon_lam_xong_thi_mo_lai_luot_khong_cho_lai(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    """Check-out rồi phòng vẫn làm xong món: mở lại lượt thì khách không quay lại
    hàng chờ của món đã làm."""
    ca, cu, order, phong = await _da_check_out_roi_chon_phong(pool, "phong_khac")
    d = await _don(pool, order)
    sv = ServiceExecutionService(pool)
    lan = await sv.bat_dau(
        order_id=order,
        expected_execution_revision=int(d["execution_revision"]),
        expected_routing_revision=int(d["routing_revision"]),
        identity=ca.dd,
        idempotency_key=_khoa(),
    )
    await sv.xong(
        order_id=order,
        attempt_id=str(lan["attempt_id"]),
        expected_execution_revision=int(
            (await _don(pool, order))["execution_revision"]
        ),
        identity=ca.dd,
        idempotency_key=_khoa(),
    )
    await HoanTacService(pool).mo_lai_luot(visit_id=cu, identity=ca.le_tan)
    assert await _hang_song(pool, order) == []


async def test_quay_thu_mon_cu_roi_xep_phong_thi_phong_phai_thay_khach(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    """Món cũ chưa trả, hôm nay quầy mới thu rồi xếp phòng: chỗ chờ nằm ở lượt cũ
    nhưng phòng vẫn phải thấy khách. Chỗ chờ bỏ quên từ hôm trước thì không hiện."""
    ca = await _dung(pool)
    cu = await _check_in(pool, ca, await _benh_nhan(pool, ca), ca.loai_kham)
    _con, order = await _kham_va_chi_dinh(pool, ca, cu)
    await _chon(pool, ca, cu, [order])
    await _lui_ngay(pool, cu)
    await _thu(pool, cu, ca.thu_ngan)
    await chay_hanh_trinh(pool)

    # Nhiều phòng cùng làm được món này: hỏi đúng phòng máy vừa xếp.
    phong = await pool.fetchval(
        "SELECT room_id::text FROM service_order WHERE id = $1::uuid", order
    )

    assert await _hang_song(pool, order) == [cu]
    thay, so_cho = await _phong_thay(pool, ca, cu, phong)
    assert thay and so_cho >= 1

    await _lui_xep_phong(pool, order)
    assert await _phong_thay(pool, ca, cu, phong) == (False, so_cho - 1)


async def _mon_cu_hom_nay_thu_va_xep_phong(
    pool: asyncpg.Pool,  # noqa: F811
) -> tuple[Any, str, str, str]:
    """Món của lượt hôm trước, hôm nay quầy thu và xếp phòng, rồi khách cũng
    check-in khám hôm nay. Trả (ca, lượt cũ, chỉ định, lượt hôm nay)."""
    ca = await _dung(pool)
    pid = await _benh_nhan(pool, ca)
    cu = await _check_in(pool, ca, pid, ca.loai_kham)
    con, order = await _kham_va_chi_dinh(pool, ca, cu)
    await LuotKhamService(pool).kham_xong(consultation_id=con, identity=ca.bac_si)
    await _chon(pool, ca, cu, [order])
    await _lui_ngay(pool, cu)
    await _thu(pool, cu, ca.thu_ngan)
    await chay_hanh_trinh(pool)
    return ca, cu, order, await _check_in(pool, ca, pid, ca.loai_kham)


async def test_mon_cu_dang_cho_o_phong_hom_nay_thi_ban_kham_khong_nhac(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    """Khách đang chờ làm đúng món ấy ở phòng: không phải "chỉ định cũ chưa làm"."""
    _ca, cu, order, moi = await _mon_cu_hom_nay_thu_va_xep_phong(pool)
    assert await _hang_song(pool, order) == [cu]
    assert await _nhac(pool, moi) == []


async def test_phong_da_goi_khach_thi_ban_kham_khong_keo_mon_di_duoc(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    """Phòng đã gọi khách vào làm món cũ. Màn bàn khám mở từ trước còn nút [Làm hôm
    nay]: bấm phải bị từ chối, chỗ chờ phòng đã gọi còn nguyên."""
    ca, cu, order, moi = await _mon_cu_hom_nay_thu_va_xep_phong(pool)
    phong = (await _don(pool, order))["room_id"]
    cho = await pool.fetchval(
        "SELECT id::text FROM queue_entry WHERE ref_id = $1::uuid"
        f" AND reason = 'SERVICE' AND status IN {_SONG}",
        order,
    )
    await LuotKhamService(pool).goi_khach(queue_entry_id=cho, identity=ca.dd)

    with pytest.raises(LuotKhamConflictError, match="không còn là chỉ định cũ"):
        await chi_dinh_cu_service.lam_hom_nay(
            pool, visit_id=moi, order_id=order, identity=ca.bac_si
        )
    assert (await _don(pool, order))["visit_id"] == cu
    assert await _hang_song(pool, order) == [cu]
    assert (await _phong_thay(pool, ca, cu, phong))[0]


async def test_quen_check_out_lan_sau_ban_kham_van_nhac_mon_da_tra(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    ca = await _dung(pool)
    pid = await _benh_nhan(pool, ca)
    cu = await _check_in(pool, ca, pid, ca.loai_kham)
    _con, order = await _kham_va_chi_dinh(pool, ca, cu)
    await _chon(pool, ca, cu, [order])
    await _thu(pool, cu, ca.thu_ngan)  # có Điều phối: thu xong tự xếp phòng
    await chay_hanh_trinh(pool)
    assert await _hang_song(pool, order) == [cu]  # khách về lúc đang chờ phòng
    await _lui_ngay(pool, cu)
    await _lui_xep_phong(pool, order)

    moi = await _check_in(pool, ca, pid, ca.loai_kham)
    assert (await _don(pool, order))["visit_id"] == cu  # máy không tự kéo sang
    assert await _nhac(pool, moi) == [order]

    await chi_dinh_cu_service.lam_hom_nay(
        pool, visit_id=moi, order_id=order, identity=ca.bac_si
    )
    assert (await _don(pool, order))["visit_id"] == moi
    # Chỗ chờ của lượt cũ đóng lại: khách không nằm ở hai lượt cùng lúc.
    assert await _hang_song(pool, order) == []

    await chi_dinh_cu_service.tra_ve(
        pool, visit_id=moi, order_id=order, identity=ca.bac_si
    )
    assert await _nhac(pool, moi) == [order]
