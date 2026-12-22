"""KB1–KB7 — tiền dịch vụ theo ngày (``docs/KE-HOACH-TAI-CHINH.md`` mục 7).

    scripts/test-nhanh.sh src/tests/services/test_tai_chinh_kb_dich_vu_db.py

Mỗi kịch bản dựng bằng lệnh thật, chạy ba lần — mỗi lần kiểm một lớp đọc của
``clinicai.services.tai_chinh.doc`` (khung: ``tests/tai_chinh_kb.py``). Số trong
``Ngay(...)`` là nghìn đồng. Phí khám để 0đ: các KB này chỉ đếm dịch vụ (phí khám
theo M1 thêm KB riêng ở chặng 2).
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import asyncpg
import pytest
import pytest_asyncio

from clinicai.services.bill_service import hoa_don_con_no
from clinicai.services.chi_dinh_service import ChiDinhService
from clinicai.services.cong_no_service import CongNoService
from clinicai.services.hoan_tac_service import HoanTacService
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.luot_kham_service import LuotKhamService
from clinicai.services.payment_service import PaymentService
from clinicai.services.service_execution_service import ServiceExecutionService
from clinicai.services.service_selection_service import (
    ServiceSelectionService,
    cho_khach_quyet,
)
from clinicai.services.tai_chinh.ghi.xu_ly_no import hoan_vi
from tests.chay_nguoi_dua_tin import chay_hanh_trinh
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_luot_kham_service_db import _nguoi
from tests.services.test_mo_phong_dong_tien_db import _lam_xong, _thu, _ve
from tests.services.test_thu_tien_xep_phong_mang_sang_db import (
    NODE,
    Ca,
    _benh_nhan,
    _check_in,
    _don,
    _dung,
    _khoa,
)
from tests.services.test_thu_truoc_lam_truoc_tick_db import day_thu_truoc
from tests.so_ck import so_ck
from tests.tai_chinh_kb import (
    BEN_NHAN,
    THEO_LOP,
    Ngay,
    SoDu,
    SoKB,
    _gio,
    chay_ben_nhan,
    lech_cac_khach,
    so_du,
)

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest_asyncio.fixture(autouse=True)
async def _lam_truoc_thu_sau(pool: asyncpg.Pool) -> AsyncIterator[None]:  # noqa: F811
    # Làm trước thu sau được (KB3, KB6) — đúng ca thật nhất.
    async with day_thu_truoc(pool, False):
        yield


# ── dựng ca ────────────────────────────────────────────────────────────────


async def _ca(pool: asyncpg.Pool, **gia_nghin: int) -> tuple[Ca, dict[str, str]]:  # noqa: F811
    """Ca có các dịch vụ ``ten=giá nghìn đồng``; phí khám 0đ. Trả (ca, ten → mã)."""
    ca = await _dung(pool)
    await pool.execute(
        "UPDATE service_price SET unit_price = 0 WHERE clinic_id = $1::uuid"
        " AND name = (SELECT name FROM service_type WHERE id = $2::uuid)",
        CLINIC,
        ca.loai_kham,
    )
    ma = {}
    for ten, gia in gia_nghin.items():
        ma[ten] = f"KB-{ten}-{uuid.uuid4().hex[:8]}"
        await pool.execute(
            'INSERT INTO service_price (clinic_id, service_code, name, "group",'
            " unit_price, node_code) VALUES ($1::uuid, $2, $3, 'dich_vu', $4, $5)",
            CLINIC,
            ma[ten],
            f"KB {ten} {ma[ten]}",
            gia * 1000,
            NODE,
        )
    return ca, ma


async def _chon_het(pool: asyncpg.Pool, ca: Ca, visit: str) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        cho = (await cho_khach_quyet(conn, CLINIC, [visit]))[visit]
    thay = [c["id"] for c in cho["chi_dinh"]]
    await ServiceSelectionService(pool).confirm(
        visit_id=visit,
        order_ids_seen=thay,
        selected_order_ids=thay,
        expected_selection_revision=int(cho["revision"]),
        identity=ca.le_tan,
        idempotency_key=_khoa(),
    )
    await chay_hanh_trinh(pool)


async def _chi_dinh(
    pool: asyncpg.Pool,  # noqa: F811
    ca: Ca,
    visit: str,
    ma: list[str],
) -> dict[str, str]:
    """Bác sĩ chỉ định các mã, khách chọn hết. Trả mã → id chỉ định."""
    con = str(
        await pool.fetchval(
            "SELECT id::text FROM consultation WHERE visit_id = $1::uuid"
            " AND kind = 'PRIMARY'",
            visit,
        )
    )
    if await pool.fetchval(
        "SELECT started_at IS NULL FROM consultation WHERE id = $1::uuid", con
    ):
        await LuotKhamService(pool).start_consultation(
            consultation_id=con, identity=ca.bac_si
        )
    await ChiDinhService(pool).dat_chi_dinh(
        consultation_id=con,
        service_codes=ma,
        identity=ca.bac_si,
        idempotency_key=_khoa(),
    )
    await _chon_het(pool, ca, visit)
    rows = await pool.fetch(
        "SELECT service_code, id::text AS id FROM service_order"
        " WHERE visit_id = $1::uuid AND service_code = ANY($2::text[])",
        visit,
        ma,
    )
    return {str(r["service_code"]): str(r["id"]) for r in rows}


async def _luot(
    pool: asyncpg.Pool,  # noqa: F811
    ca: Ca,
    ma: dict[str, str],
    lop: str,
) -> tuple[str, dict[str, str], SoKB]:
    """Lượt có mọi dịch vụ của ca. Trả (lượt, ten → id chỉ định, sổ kiểm đã mở)."""
    pid = await _benh_nhan(pool, ca)
    visit = await _check_in(pool, ca, pid, ca.loai_kham)
    theo_ma = await _chi_dinh(pool, ca, visit, list(ma.values()))
    so = SoKB(pool, lop, CLINIC, pid)
    await so.mo()
    return visit, {ten: theo_ma[m] for ten, m in ma.items()}, so


async def _xac_minh(pool: asyncpg.Pool, ca: Ca, visit: str, cid: str) -> None:  # noqa: F811
    await PaymentService(pool).xac_minh_dien_tu(
        payment_cycle_id=cid,
        visit_id=visit,
        kind="dich_vu",
        reference=f"FT{uuid.uuid4().hex[:8]}",
        identity=ca.thu_ngan,
        so_tien_thuc_nhan=await so_ck(pool, cid),
    )


async def _bo(pool: asyncpg.Pool, ca: Ca, order: str) -> None:  # noqa: F811
    await HoanTacService(pool).huy_chi_dinh(
        order_id=order, identity=ca.bac_si, xac_nhan=True, ly_do="Khách không làm"
    )


async def _hoan_tac_xong(pool: asyncpg.Pool, ca: Ca, order: str) -> None:  # noqa: F811
    await HoanTacService(pool).hoan_tac_xong_dich_vu(
        order_id=order, identity=ca.bac_si, ly_do="Bấm xong nhầm", xac_nhan=True
    )


async def _lan_dang_lam(pool: asyncpg.Pool, order: str) -> tuple[str, int]:  # noqa: F811
    """(lần làm mới nhất, execution_revision) — hoàn tác "xong" mở lại lần này."""
    lan = await pool.fetchval(
        "SELECT id::text FROM service_execution_attempt"
        " WHERE service_order_id = $1::uuid ORDER BY attempt_no DESC LIMIT 1",
        order,
    )
    return str(lan), int((await _don(pool, order))["execution_revision"])


async def _xong_lai(pool: asyncpg.Pool, ca: Ca, order: str) -> None:  # noqa: F811
    lan, rev = await _lan_dang_lam(pool, order)
    await ServiceExecutionService(pool).xong(
        order_id=order,
        attempt_id=lan,
        expected_execution_revision=rev,
        identity=ca.dd,
        idempotency_key=_khoa(),
    )


async def _huy_bat_dau(pool: asyncpg.Pool, ca: Ca, order: str) -> None:  # noqa: F811
    lan, rev = await _lan_dang_lam(pool, order)
    await ServiceExecutionService(pool).huy_bat_dau(
        order_id=order,
        attempt_id=lan,
        expected_execution_revision=rev,
        identity=ca.dd,
        idempotency_key=_khoa(),
    )


# ── chín kịch bản (KB8 thuốc, KB9 liệu trình: test_tai_chinh_kb_thuoc_lt_db) ──


@THEO_LOP
async def test_kb1_chi_a(pool: asyncpg.Pool, lop: str) -> None:  # noqa: F811
    """Phiếu 3.000k giảm 300k, CK 2.700k; khám, siêu âm xong; OGTT huỷ.

    Chị A lấy lại 400k trong ví 900k → ví còn 500k, thực thu 2.300k: đúng số trong
    tài liệu anh Quang."""
    ca, ma = await _ca(pool, kham=800, sa=1200, ogtt=1000)
    v, o, so = await _luot(pool, ca, ma, lop)
    async with pool.acquire() as conn:
        hd = await hoa_don_con_no(conn, clinic_id=CLINIC, visit_id=v)
    kq = await PaymentService(pool).record_payment(
        visit_id=v,
        kind="dich_vu",
        amount=None,
        clinic_patient_id=None,
        identity=ca.thu_ngan,
        bill_revision=hd.revision,
        method="TRANSFER",
        idempotency_key=_khoa(),
        discount_type="AMOUNT",
        discount_value=300_000,
        discount_reason="Khách quen",
    )
    await _xac_minh(pool, ca, v, str(kq["payment_cycle_id"]))
    # Giảm 300k chia theo tỉ lệ giá — dựng đúng ca thì mới tin được kỳ vọng.
    sau_giam = {
        str(r["source_id"]): int(r["con"])
        for r in await pool.fetch(
            # line_total đã trừ phần giảm (discount_allocated chỉ để xem).
            "SELECT source_id, line_total AS con"
            " FROM payment_bill_line WHERE visit_id = $1::uuid"
            " AND source_type = 'service_order'",
            v,
        )
    }
    assert sau_giam == {o["kham"]: 720_000, o["sa"]: 1_080_000, o["ogtt"]: 900_000}
    await _lam_xong(pool, ca, o["kham"])
    await _lam_xong(pool, ca, o["sa"])
    await _bo(pool, ca, o["ogtt"])
    async with pool.acquire() as conn:
        ql = await _nguoi(conn, ca.loc, "MANAGEMENT")
    kq = await hoan_vi(
        pool,
        ql,
        visit_id=v,
        ly_do="Chị A lấy lại 400k",
        method="CASH",
        so_tien=400_000,
    )
    assert kq["so_tien"] == 400_000
    await so.het_ngay(Ngay(tien=2300, dt=1800, vi=500))
    await so.ket_thuc()


@THEO_LOP
async def test_kb2_tra_truoc_hom_nay_lam_ngay_mai(pool: asyncpg.Pool, lop: str) -> None:  # noqa: F811
    ca, ma = await _ca(pool, sa=1080)
    v, o, so = await _luot(pool, ca, ma, lop)
    await _xac_minh(pool, ca, v, await _thu(pool, ca, v, method="TRANSFER"))
    await so.het_ngay(Ngay(tien=1080, nt=1080))
    await _lam_xong(pool, ca, o["sa"])
    await so.het_ngay(Ngay(dt=1080))
    await so.ket_thuc()


@THEO_LOP
async def test_kb3_kb4_tra_thieu_roi_hom_sau_tra_no(
    pool: asyncpg.Pool,  # noqa: F811
    lop: str,
) -> None:
    """Làm xong 2.000k, khách trả 1.500k (phần đã thu trước khi BS thêm dịch vụ
    500k), ghi nợ, về. Hôm sau quay lại trả 500k."""
    ca, ma = await _ca(pool, chinh=1500, them=500)
    v, o, so = await _luot(pool, ca, {"chinh": ma["chinh"]}, lop)
    await _lam_xong(pool, ca, o["chinh"])
    await _thu(pool, ca, v)
    them = (await _chi_dinh(pool, ca, v, [ma["them"]]))[ma["them"]]
    await _lam_xong(pool, ca, them)
    await CongNoService(pool).ghi(identity=ca.le_tan, visit_id=v, ly_do="Quên ví")
    await _ve(pool, ca, v)
    await so.het_ngay(Ngay(tien=1500, dt=2000, no=500))
    await _thu(pool, ca, v)
    await so.het_ngay(Ngay(tien=500))
    await so.ket_thuc()


@THEO_LOP
async def test_kb5_cho_hoan_hom_nay_chi_ngay_mai(pool: asyncpg.Pool, lop: str) -> None:  # noqa: F811
    ca, ma = await _ca(pool, sa=400)
    v, o, so = await _luot(pool, ca, ma, lop)
    await _xac_minh(pool, ca, v, await _thu(pool, ca, v, method="TRANSFER"))
    await _bo(pool, ca, o["sa"])
    # Khách trả CK → hoàn thừa mặc định CK: khoản CHỜ, chưa ra tiền.
    await HoanTienService(pool).hoan_tien_thua(identity=ca.thu_ngan, visit_id=v)
    await so.het_ngay(Ngay(tien=400, ch=400))
    rid = await pool.fetchval(
        "SELECT refund_id::text FROM payment_refund WHERE visit_id = $1::uuid", v
    )
    await HoanTienService(pool).xac_nhan(
        identity=ca.thu_ngan, refund_id=str(rid), reference="FT-HOAN-KB5"
    )
    await so.het_ngay(Ngay(tien=-400))
    await so.ket_thuc()


@THEO_LOP
async def test_kb6_hom_nay_tra_lai_dich_vu_da_lam_tien_vao_vi(
    pool: asyncpg.Pool,  # noqa: F811
    lop: str,
) -> None:
    ca, ma = await _ca(pool, sa=1080)
    v, o, so = await _luot(pool, ca, ma, lop)
    await _thu(pool, ca, v)
    await _lam_xong(pool, ca, o["sa"])
    await so.het_ngay(Ngay(tien=1080, dt=1080))
    await _hoan_tac_xong(pool, ca, o["sa"])
    await _huy_bat_dau(pool, ca, o["sa"])
    await _bo(pool, ca, o["sa"])  # khách để lại lần sau dùng — tự vào ví (3d)
    await so.het_ngay(Ngay(dt=-1080, vi=1080))
    await so.ket_thuc()


@THEO_LOP
async def test_kb7_hoan_tac_lam_xong_hom_sau(pool: asyncpg.Pool, lop: str) -> None:  # noqa: F811
    ca, ma = await _ca(pool, sa=500)
    v, o, so = await _luot(pool, ca, ma, lop)
    await _thu(pool, ca, v)
    await _lam_xong(pool, ca, o["sa"])
    await so.het_ngay(Ngay(tien=500, dt=500))
    await _hoan_tac_xong(pool, ca, o["sa"])
    await so.het_ngay(Ngay(dt=-500, nt=500))
    await _xong_lai(pool, ca, o["sa"])
    await so.het_ngay(Ngay(dt=500))
    await so.ket_thuc()


async def test_so_van_can_khi_chuyen_khoan_con_cho(pool: asyncpg.Pool) -> None:  # noqa: F811
    """CK chờ: tiền chưa vào dòng tiền nhưng sổ đã coi là đã trả — phép cân trừ
    khoản đang chờ ở MỌI bước: chưa làm, làm xong, bỏ dịch vụ, xác minh."""
    ca, ma = await _ca(pool, sa=700, ogtt=500)
    v, o, so = await _luot(pool, ca, ma, "nghia_vu")
    moc = [so.moc[0]]

    async def so_du_luc_nay() -> SoDu:
        async with pool.acquire() as conn:
            return await so_du(
                conn, clinic_id=CLINIC, clinic_patient_id=so.pid, luc=moc[-1]
            )

    async def buoc(ten: str) -> None:
        await chay_ben_nhan(pool, *BEN_NHAN)
        moc.append(await _gio(pool))
        async with pool.acquire() as conn:
            for tu in (moc[0], moc[-2]):
                lech = await lech_cac_khach(conn, CLINIC, tu=tu, den=moc[-1])
                assert so.pid not in lech, f"{ten}: lệch {lech.get(so.pid)}đ"

    cid = await _thu(pool, ca, v, method="TRANSFER")
    await buoc("CK chờ, chưa làm")
    await _lam_xong(pool, ca, o["sa"])
    await buoc("làm xong, CK còn chờ")
    await _bo(pool, ca, o["ogtt"])
    await buoc("bỏ dịch vụ, CK còn chờ")
    du = await so_du_luc_nay()
    assert (du.vi, du.khach_no) == (0, 0), "tiền chưa về thì chưa thành ví, không nợ"
    await _xac_minh(pool, ca, v, cid)
    await buoc("xác minh xong")
    du = await so_du_luc_nay()
    assert (du.vi, du.nhan_truoc) == (500_000, 0)
