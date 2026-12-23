"""Các lỗi tiền đã báo ở hồ sơ 22–23/12/2026, dựng lại đúng số trong hồ sơ (24/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_tien_loi_da_bao_2412_db.py

Bài xanh = lỗi đã hết ở bản này. Bài ``xfail(strict)`` = lỗi còn, quy tắc chưa ai chốt.
"""

# ruff: noqa: F811 — fixture pool được import từ bộ test đang có.

from __future__ import annotations

from datetime import UTC, datetime

import asyncpg
import pytest

from clinicai.events.catalogue import SO_NO
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.tai_chinh import dau_ky
from clinicai.services.tai_chinh.doc.da_chot import chot_moi
from clinicai.services.tai_chinh.doc.tong_hop import tong_hop_ky
from tests.services.test_check_in_lai_sau_hoan_tac_db import CLINIC, pool  # noqa: F401
from tests.services.test_mo_phong_dong_tien_db import _lam_xong
from tests.services.test_so_tre_va_hong_db import HAI_SO, So
from tests.services.test_tai_chinh_bao_cao_db import _thu_giam
from tests.services.test_tai_chinh_dau_ky_db import _bat_so_bay_gio
from tests.services.test_tai_chinh_kb_dich_vu_db import (  # noqa: F401
    _bo,
    _ca,
    _lam_truoc_thu_sau,
    _luot,
    _xac_minh,
)
from tests.services.test_tai_chinh_sua_loi_2312_db import (  # noqa: F401
    _tep,
    da_nap_dau_ky,
)
from tests.services.test_thu_mot_phan_db import _tra
from tests.services.test_tra_bang_vi_db import _luot_moi, _tra_vi
from tests.tai_chinh_kb import BEN_NHAN, _gio, chay_ben_nhan, lech_cac_khach, so_du

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000


# ── G1: 1.680k so với 1.080k ────────────────────────────────────────────────


async def test_g1_tien_vi_khong_len_hoa_don_hai_lan(pool: asyncpg.Pool) -> None:
    """Khách đưa 1.080k, bỏ món; lượt sau dùng ví trả 600k. Khách đưa phòng khám
    đúng 1.080k thì tệp hoá đơn cộng 1.080k, không 1.680k."""
    ca, ma = await _ca(pool, a=1080, b=600)
    v1, o, so = await _luot(pool, ca, {"a": ma["a"]}, "dong_tien")
    await _tra(pool, ca, v1)
    await _bo(pool, ca, o["a"])
    v2, _ = await _luot_moi(pool, ca, so.pid, ma["b"])
    await _tra_vi(pool, ca, v2)
    tep = await _tep(pool, ca, [v1, v2])
    assert sum(tep.values()) == 1080 * K, tep


# ── G2: thu trước mốc, làm sau ──────────────────────────────────────────────


async def test_g2_thu_truoc_moc_lam_sau_van_co_doanh_thu(
    pool: asyncpg.Pool, da_nap_dau_ky: None
) -> None:
    ca, ma = await _ca(pool, a=1000)
    v, o, _so = await _luot(pool, ca, ma, "doanh_thu")
    await _tra(pool, ca, v)
    await chay_ben_nhan(pool, *BEN_NHAN)
    await pool.execute(
        "UPDATE visit SET created_at = '2000-01-01' WHERE visit_id = $1::uuid", v
    )
    await _lam_xong(pool, ca, o["a"])
    await chay_ben_nhan(pool, *BEN_NHAN)
    ds = await pool.fetch(
        "SELECT loai, so_tien FROM so_doanh_thu WHERE visit_id = $1::uuid", v
    )
    assert [(r["loai"], int(r["so_tien"])) for r in ds] == [("GHI_NHAN", 1000 * K)]


@pytest.mark.xfail(
    strict=True,
    reason="G2 phần còn lại: việc làm xong đúng lúc đang nạp số đầu kỳ bị gộp vào số"
    " đầu kỳ. Bật sổ ngoài giờ khám thì không gặp.",
)
async def test_g2_lam_xong_trong_luc_dang_nap(pool: asyncpg.Pool) -> None:
    """Đã bật sổ (mốc chạy), máy đang nạp lượt cũ thì khách làm xong việc: việc xảy ra
    SAU mốc nên phải là doanh thu hôm nay, không phải số đầu kỳ."""
    ca, ma = await _ca(pool, a=1000)
    v, o, _so = await _luot(pool, ca, ma, "doanh_thu")
    await _tra(pool, ca, v)
    await pool.execute(
        "UPDATE visit SET created_at = created_at - interval '1 day'"
        " WHERE visit_id = $1::uuid",
        v,
    )
    await pool.execute(
        "UPDATE event_delivery SET status = 'DONE', processed_at = now()"
        " WHERE consumer = ANY($1::text[]) AND status <> 'DONE'",
        HAI_SO,
    )
    await _bat_so_bay_gio(pool)
    # Vòng đầu chỉ đặt mốc: lô 0 lượt… rồi khách làm xong, rồi mới nạp tới lượt ấy.
    await pool.execute(
        "UPDATE tai_chinh_moc SET bat_dau = clock_timestamp(),"
        " nap_bat_dau = clock_timestamp() WHERE clinic_id = $1::uuid",
        CLINIC,
    )
    await _lam_xong(pool, ca, o["a"])
    while await dau_ky.nap_mot_vong(pool):
        pass
    await chay_ben_nhan(pool, *BEN_NHAN)
    ds = await pool.fetch(
        "SELECT loai, so_tien FROM so_doanh_thu WHERE visit_id = $1::uuid ORDER BY id",
        v,
    )
    assert [(r["loai"], int(r["so_tien"])) for r in ds] == [("GHI_NHAN", 1000 * K)]


# ── F1: báo "Khớp" khi thiếu ────────────────────────────────────────────────


@pytest.mark.parametrize("trang_thai", ["DEAD", "PENDING"])
async def test_f1_thieu_su_kien_khong_bao_khop(
    pool: asyncpg.Pool, trang_thai: str
) -> None:
    """Làm xong 700k chưa thu, máy ghi sổ bỏ sót (hoặc chưa kịp): cả hai sổ cùng
    thiếu nên phép cân tự khép. Báo cáo không được nói "Khớp"."""
    s = await So(pool).mo(a=700)
    await chay_ben_nhan(pool, *BEN_NHAN)
    dau = await _gio(pool)
    await _lam_xong(pool, s.ca, s.o["a"])
    await s.dong_giao(trang_thai, cho_giay=3600)
    async with pool.acquire() as conn:
        can = (await tong_hop_ky(conn, CLINIC, tu=dau, den=await _gio(pool)))["can"]
    print("F1", trang_thai, can)
    assert can["tinh_trang"] != "KHOP"


# ── F2: worker trễ, sổ nợ đang chạy ở prod ──────────────────────────────────


@pytest.mark.xfail(
    strict=True,
    reason="F2 phần sổ nợ cũ: so_no đọc trạng thái lúc máy chạy, không chụp lúc bấm."
    " Có từ trước PR 723; kế hoạch: chuyển dòng nợ sang so_nghia_vu.",
)
async def test_f2_so_no_cu_ghi_dung_luc_khi_worker_tre(pool: asyncpg.Pool) -> None:
    """Hôm trước làm xong 1.000k chưa trả (khách nợ), hôm sau trả; máy ghi sổ chạy muộn
    sang hôm sau. ``so_no`` của hôm trước phải có khoản nợ 1.000k."""
    s = await So(pool).mo(a=1000)
    await _lam_xong(pool, s.ca, s.o["a"])
    await s.het_ngay()
    await _tra(pool, s.ca, s.v)
    await s.het_ngay()
    await chay_ben_nhan(pool, SO_NO)
    ds = await pool.fetch(
        "SELECT chieu, so_tien, luc < $2 AS hom_truoc FROM so_no"
        " WHERE visit_id = $1::uuid ORDER BY id",
        s.v,
        s.moc[1],
    )
    print("F2", [dict(r) for r in ds])
    assert sum(int(r["so_tien"]) for r in ds if r["hom_truoc"]) == 1000 * K


async def test_f2_so_moi_ghi_dung_luc_khi_worker_tre(pool: asyncpg.Pool) -> None:
    s = await So(pool).mo(a=1000)
    await _lam_xong(pool, s.ca, s.o["a"])
    await s.het_ngay()
    await _tra(pool, s.ca, s.v)
    await s.het_ngay()
    await chay_ben_nhan(pool, *BEN_NHAN)
    assert await s.ngay(1) == (1000, 1000, 0)
    assert await s.ngay(2) == (0, 0, 0)


# ── F3: hoàn chuyển khoản cho dịch vụ đã làm ────────────────────────────────


@pytest.mark.xfail(
    strict=True,
    reason="F3: hoàn chuyển khoản giảm doanh thu ngày LẬP hay ngày CHI — chưa ai chốt.",
)
@pytest.mark.parametrize("ket", ["CHI", "FAILED"])
async def test_f3_hoan_chuyen_khoan_dich_vu_da_lam_ngay_nao_cung_can(
    pool: asyncpg.Pool, ket: str
) -> None:
    """Ngày 1 thu 1.000k và làm xong. Ngày 2 lập phiếu hoàn chuyển khoản. Ngày 3 tiền
    đi (hoặc chuyển hỏng). Chốt cách nào thì mỗi ngày cũng phải cân."""
    s = await So(pool).mo(a=1000)
    cid = await _tra(pool, s.ca, s.v, method="TRANSFER")
    await _xac_minh(pool, s.ca, s.v, cid)
    await _lam_xong(pool, s.ca, s.o["a"])
    await chay_ben_nhan(pool, *BEN_NHAN)
    await s.het_ngay()
    line = await pool.fetchrow(
        "SELECT id::text AS id, quantity FROM payment_bill_line"
        " WHERE payment_cycle_id = $1::uuid AND source_id = $2",
        cid,
        s.o["a"],
    )
    kq = await HoanTienService(pool).tao(
        identity=s.ca.thu_ngan,
        payment_cycle_id=cid,
        visit_id=s.v,
        kind="dich_vu",
        dong=[{"payment_bill_line_id": line["id"], "so_luong": line["quantity"]}],
        method="TRANSFER",
        reason="Khách không hài lòng",
    )
    await chay_ben_nhan(pool, *BEN_NHAN)
    await s.het_ngay()
    if ket == "CHI":
        await HoanTienService(pool).xac_nhan(
            identity=s.ca.thu_ngan, refund_id=kq["refund_id"], reference="FT12345"
        )
    else:
        await HoanTienService(pool).dong(
            identity=s.ca.thu_ngan,
            refund_id=kq["refund_id"],
            trang_thai="FAILED",
            reason="Sai số tài khoản",
        )
    await chay_ben_nhan(pool, *BEN_NHAN)
    await s.het_ngay()
    async with pool.acquire() as conn:
        lech = [
            (await lech_cac_khach(conn, CLINIC, tu=s.moc[i], den=s.moc[i + 1])).get(
                s.pid, 0
            )
            for i in range(3)
        ]
    assert lech == [0, 0, 0]


# ── F4: "chốt mới" của ngày cũ ──────────────────────────────────────────────


@pytest.mark.xfail(
    strict=True,
    reason="F4: 'chốt mới' giữ số lúc chốt hay theo giá sau giảm — chưa ai chốt.",
)
async def test_f4_chot_moi_ngay_cu_khong_doi(pool: asyncpg.Pool) -> None:
    s = await So(pool).mo(a=1000)
    tu, den = datetime(2000, 1, 1, tzinfo=UTC), await _gio(pool)

    async def chot() -> int:
        async with pool.acquire() as conn:
            kq = await chot_moi(conn, CLINIC, tu=tu, den=den)
        return sum(d["so_tien"] or 0 for d in kq["dong"] if d["visit_id"] == s.v)

    assert await chot() == 1000 * K
    await _thu_giam(pool, s.ca, s.v, 100_000)
    assert await chot() == 1000 * K, "hôm sau giảm 100k thì số hôm trước thành 900k"


# ── D2: trả thiếu thì tiền vào món nào ──────────────────────────────────────


async def _tra_700(pool: asyncpg.Pool, truoc: str) -> tuple[int, int]:
    """Siêu âm 1.000k chưa làm, xét nghiệm 500k đã làm, khách trả 700k. ``truoc``: món
    đứng đầu hoá đơn. Trả (khách nợ, nhận trước), nghìn đồng."""
    s = await So(pool).mo(sa=1000, xn=500)
    await pool.execute(
        "UPDATE service_order SET created_at = created_at - interval '1 minute'"
        " WHERE id = $1::uuid",
        s.o[truoc],
    )
    await _tra(pool, s.ca, s.v, 700)
    await _lam_xong(pool, s.ca, s.o["xn"])
    await chay_ben_nhan(pool, *BEN_NHAN)
    async with pool.acquire() as conn:
        sd = await so_du(
            conn, luc=await _gio(pool), clinic_id=CLINIC, clinic_patient_id=s.pid
        )
    return sd.khach_no // K, sd.nhan_truoc // K


@pytest.mark.parametrize(("truoc", "mong"), [("sa", (500, 700)), ("xn", (0, 200))])
async def test_d2_dang_chia_theo_thu_tu_hoa_don(
    pool: asyncpg.Pool, truoc: str, mong: tuple[int, int]
) -> None:
    """Ghim hành vi ĐANG CHẠY: tiền trả đủ món đứng trước. Đảo thứ tự thì đỏ."""
    assert await _tra_700(pool, truoc) == mong


async def test_d2_hai_mon_chi_dinh_cung_luc_thu_tu_bat_ky(pool: asyncpg.Pool) -> None:
    """Hai món bác sĩ chỉ định trong một lần bấm có cùng ``created_at``: hoá đơn xếp
    theo mã ngẫu nhiên, nên món nào được trả trước là ngẫu nhiên."""
    s = await So(pool).mo(sa=1000, xn=500)
    gio = await pool.fetch(
        "SELECT DISTINCT created_at FROM service_order WHERE id = ANY($1::uuid[])",
        list(s.o.values()),
    )
    assert len(gio) == 1
