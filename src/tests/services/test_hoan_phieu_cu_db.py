"""Hoàn tiền cho phiếu ngày cũ (Tuyền chốt 22/12/2026: hoàn mới chỉ Quản lý).

    scripts/test-nhanh.sh src/tests/services/test_hoan_phieu_cu_db.py

Ma trận: Quản lý / thu ngân × phiếu hôm nay / phiếu cũ; khoản hoàn chuyển khoản
qua đêm vẫn đóng được; ô tổng quầy hôm nay khớp tiền rời két, ngày cũ giữ nguyên.
"""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

import asyncpg
import pytest

from clinicai.api.identity import ClinicRole, StaffIdentity
from clinicai.core.clock import CLINIC_TZ, hom_nay_vn
from clinicai.core.exceptions import SafetyGateError
from clinicai.services.cashier_board_service import CashierBoardService
from clinicai.services.cashier_scope_service import visible_refunds
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.tai_chinh.ghi.hoan_phieu_cu import gan_co_hoan, la_phieu_cu
from tests.services.test_doi_tac_tu_thu_db import _nguoi_vai
from tests.services.test_tien_thuoc_cp1_db import Quay, tao_quay
from tests.services.test_tien_thuoc_cp2_db import _thu_pt

pytest_plugins = ["tests.services.test_luot_kham_service_db"]


async def _phieu(pool: asyncpg.Pool, so_ngay: int = 0) -> tuple[Quay, str]:
    """Một lần thu 150k tiền mặt, lùi ``so_ngay`` ngày."""
    q = await tao_quay(pool)
    ma = str((await _thu_pt(q, "CASH"))["payment_cycle_id"])
    if so_ngay:
        # DB cấm sửa giờ của phiếu đã thu; tắt trigger trong giao dịch này để dựng
        # phiếu cũ (như test_thu_dich_vu_nhieu_lan_db).
        async with pool.acquire() as conn, conn.transaction():
            await conn.execute("SET LOCAL session_replication_role = replica")
            await conn.execute(
                "UPDATE payment_cycle"
                " SET paid_at = paid_at - make_interval(days => $2),"
                " created_at = created_at - make_interval(days => $2)"
                " WHERE payment_cycle_id = $1::uuid",
                ma,
                so_ngay,
            )
    return q, ma


async def _hoan(q: Quay, ma: str, ai: StaffIdentity, method: str = "CASH") -> str:
    dong = await q.pool.fetchval(
        "SELECT id::text FROM payment_bill_line WHERE payment_cycle_id = $1::uuid",
        ma,
    )
    kq = await HoanTienService(q.pool).tao(
        identity=ai,
        payment_cycle_id=ma,
        visit_id=q.visit_id,
        kind="dich_vu",
        dong=[{"payment_bill_line_id": dong, "so_luong": 1}],
        method=method,
        reason="Khách không làm nữa",
    )
    return str(kq["refund_id"])


async def _tab(q: Quay, ai: StaffIdentity, ngay: date, **kw: Any) -> dict[str, Any]:
    d = ngay.isoformat()
    return await CashierBoardService(q.pool).giao_dich(
        identity=ai, tu=d, den=d, **{"kind": "dich_vu", **kw}
    )


@pytest.mark.db
@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("vai", "so_ngay", "duoc"),
    [
        ("MANAGEMENT", 0, True),
        ("MANAGEMENT", 1, True),
        ("CASHIER", 0, True),
        ("CASHIER", 1, False),
        ("TRUONG_CA", 1, False),
    ],
)
async def test_hoan_moi_phieu_cu_chi_quan_ly(
    pool: asyncpg.Pool, vai: str, so_ngay: int, duoc: bool
) -> None:
    q, ma = await _phieu(pool, so_ngay)
    ai = q.thu_ngan if vai == "CASHIER" else await _nguoi_vai(q, vai)
    if vai == "TRUONG_CA":  # trưởng ca đang trực: được cấp thu thay cho lượt này
        ai = replace(ai, cashier_head_scope=("dich_vu", q.visit_id, ai.location_id))
    if duoc:
        await _hoan(q, ma, ai)
    else:
        with pytest.raises(SafetyGateError, match="chỉ Quản lý"):
            await _hoan(q, ma, ai)
    so = await pool.fetchval(
        "SELECT count(*) FROM payment_refund WHERE payment_cycle_id = $1::uuid", ma
    )
    assert so == int(duoc)


@pytest.mark.db
@pytest.mark.asyncio
@pytest.mark.parametrize("cach", ["xac_nhan", "FAILED", "CANCELLED"])
async def test_khoan_hoan_qua_dem_thu_ngan_van_dong_duoc(
    pool: asyncpg.Pool, cach: str
) -> None:
    q, ma = await _phieu(pool, 1)
    ma_hoan = await _hoan(q, ma, await _nguoi_vai(q, "MANAGEMENT"), "TRANSFER")
    svc = HoanTienService(pool)
    if cach == "xac_nhan":
        kq = await svc.xac_nhan(
            identity=q.thu_ngan, refund_id=ma_hoan, reference=f"FT{uuid.uuid4().hex}"
        )
        assert kq["status"] == "COMPLETED"
    else:
        kq = await svc.dong(
            identity=q.thu_ngan,
            refund_id=ma_hoan,
            trang_thai=cach,
            reason="Khách đổi ý",
        )
        assert kq["status"] == cach


@pytest.mark.db
@pytest.mark.asyncio
async def test_tong_quay_hom_nay_khop_ket_ngay_cu_giu_nguyen(
    pool: asyncpg.Pool,
) -> None:
    q, ma = await _phieu(pool, 3)
    ql = await _nguoi_vai(q, "MANAGEMENT")
    nay = hom_nay_vn()
    cu = nay - timedelta(days=3)
    truoc, cu_truoc = await _tab(q, ql, nay), await _tab(q, ql, cu)

    cho = await _hoan(q, ma, ql, "TRANSFER")
    assert (await _tab(q, ql, nay))["thuc_thu"] == truoc["thuc_thu"], (
        "chuyển khoản còn chờ chưa phải tiền ra"
    )
    await HoanTienService(pool).xac_nhan(
        identity=q.thu_ngan, refund_id=cho, reference=f"FT{uuid.uuid4().hex}"
    )

    sau = await _tab(q, ql, nay)
    assert sau["thuc_thu"] == truoc["thuc_thu"] - 150_000
    k = next(x for x in sau["hoan_phieu_truoc"] if x["refund_id"] == cho)
    assert (k["so_tien"], k["hinh_thuc"]) == (150_000, "TRANSFER")
    assert datetime.fromisoformat(k["thu_luc"]).astimezone(CLINIC_TZ).date() == cu
    assert (await _tab(q, ql, cu))["thuc_thu"] == cu_truoc["thuc_thu"]
    assert (await _tab(q, ql, cu))["hoan_phieu_truoc"] == cu_truoc["hoan_phieu_truoc"]

    # Quầy thuốc, cơ sở khác, người khác xem sổ của mình: không thấy khoản này.
    khac = replace(ql, location_id=str(uuid.uuid4()))
    khac_nguoi = await _nguoi_vai(q, "CASHIER")
    dau = datetime.combine(nay, datetime.min.time(), CLINIC_TZ)
    ca = {"scope_starts": [dau], "scope_ends": [dau + timedelta(days=1)]}
    ngoai = [
        await _tab(q, ql, nay, kind="thuoc"),
        await _tab(q, khac, nay),
        await _tab(q, khac_nguoi, nay, **ca, scope_actor=khac_nguoi.staff_id),
    ]
    for t in ngoai:
        assert cho not in {x["refund_id"] for x in t["hoan_phieu_truoc"]}
    # Người chi khoản hoàn: tiền rời ngăn kéo của họ nên sổ của họ có trừ.
    cua_ho = await _tab(q, q.thu_ngan, nay, **ca, scope_actor=q.thu_ngan.staff_id)
    assert cho in {x["refund_id"] for x in cua_ho["hoan_phieu_truoc"]}
    assert cua_ho["thuc_thu"] == -150_000


@pytest.mark.db
@pytest.mark.asyncio
async def test_hoan_phieu_hom_nay_khong_tru_hai_lan(pool: asyncpg.Pool) -> None:
    q, ma = await _phieu(pool)
    ql = await _nguoi_vai(q, "MANAGEMENT")
    truoc = await _tab(q, ql, hom_nay_vn())
    ma_hoan = await _hoan(q, ma, q.thu_ngan)
    sau = await _tab(q, ql, hom_nay_vn())
    assert sau["thuc_thu"] == truoc["thuc_thu"] - 150_000
    assert ma_hoan not in {x["refund_id"] for x in sau["hoan_phieu_truoc"]}


def test_phieu_cu_tinh_theo_ngay_viet_nam() -> None:
    nay = date(2026, 12, 22)
    gio = datetime(2026, 12, 22, tzinfo=CLINIC_TZ)
    assert la_phieu_cu(gio - timedelta(seconds=1), nay)
    assert not la_phieu_cu(gio, nay)
    assert not la_phieu_cu(None, nay)


def test_co_nut_theo_tung_phieu() -> None:
    thu = StaffIdentity(
        staff_id="s",
        auth_user_id="a",
        full_name="Người thử",
        department="",
        role=ClinicRole.CASHIER,
        clinic_id="c",
        location_id="l",
        location_name="Cơ sở thử",
    )
    ql = replace(thu, role=ClinicRole.MANAGEMENT)
    nay = datetime.now(CLINIC_TZ)
    lan: list[dict[str, Any]] = [
        {"id": "moi", "paid_at": nay, "kind": "dich_vu"},
        {"id": "cu", "paid_at": nay - timedelta(days=1), "kind": "dich_vu"},
        {"id": "cho", "paid_at": None, "kind": "dich_vu"},
    ]

    def _co(ai: StaffIdentity, thu_duoc: bool) -> dict[str, tuple[bool, bool]]:
        h: dict[str, dict[str, Any]] = {"moi": {}, "cu": {}}
        gan_co_hoan(ai, h, lan, {"dich_vu": thu_duoc})
        return {k: (v["duoc_hoan_moi"], v["duoc_xu_ly"]) for k, v in h.items()}

    assert _co(ql, True) == {"moi": (True, True), "cu": (True, True)}
    assert _co(thu, True) == {"moi": (True, True), "cu": (False, True)}
    assert _co(thu, False) == {"moi": (False, False), "cu": (False, False)}


def test_truong_ca_van_thay_khoan_hoan_con_treo() -> None:
    dau = datetime(2026, 12, 20, tzinfo=CLINIC_TZ)
    sau = dau + timedelta(days=2)
    v = {
        "khoan_hoan": [
            {"refund_id": "treo", "status": "PENDING", "created_at": sau},
            {"refund_id": "xong", "status": "COMPLETED", "created_at": sau},
        ]
    }
    kq = visible_refunds(v, [dau], [dau + timedelta(days=1)])
    assert kq is not None
    assert [k["refund_id"] for k in kq["khoan_hoan"]] == ["treo"]
