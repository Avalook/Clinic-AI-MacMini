"""Worker trễ hoặc hỏng giữa chừng: hai sổ tài chính vẫn ghi đúng NGÀY (lỗi T2).

    scripts/test-nhanh.sh src/tests/services/test_so_tre_va_hong_db.py

"Ngày" = khoảng giờ máy DB [mốc trước, mốc sau), như ``tai_chinh_kb``. Worker trễ =
bấm hết các ngày rồi mới chạy bên nhận. Worker hỏng = dòng giao ở ``DEAD``.
"""

from __future__ import annotations

import random
from datetime import datetime

import asyncpg
import pytest

from clinicai.core.exceptions import ClinicAIBaseException
from clinicai.events.catalogue import SO_DOANH_THU, SO_NGHIA_VU
from clinicai.events.worker import lam_mot_dong
from clinicai.services.tai_chinh.doc.doanh_thu import doanh_thu_thuan
from clinicai.services.tai_chinh.gia_tri import gia_tri_cac_luot
from clinicai.services.tai_chinh.so_nghia_vu import doc_so_du
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_mo_phong_ba_so_db import Khach
from tests.services.test_mo_phong_dong_tien_db import _lam_xong
from tests.services.test_tai_chinh_bao_cao_db import _thu_giam
from tests.services.test_tai_chinh_kb_dich_vu_db import (  # noqa: F401
    _ca,
    _hoan_tac_xong,
    _lam_truoc_thu_sau,
    _luot,
)
from tests.services.test_thu_mot_phan_db import _tra
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca
from tests.tai_chinh_kb import BEN_NHAN, _gio, chay_ben_nhan, lech_cac_khach, so_du

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000
HAI_SO = [SO_DOANH_THU, SO_NGHIA_VU]


class So:
    """Một khách, các mốc hết ngày, đọc doanh thu và số dư từng ngày."""

    def __init__(self, p: asyncpg.Pool):
        self.p = p
        self.ca: Ca
        self.v, self.pid = "", ""
        self.o: dict[str, str] = {}
        self.moc: list[datetime] = []

    async def mo(self, **gia: int) -> So:
        self.ca, ma = await _ca(self.p, **gia)
        self.moc.append(await _gio(self.p))
        self.v, self.o, so = await _luot(self.p, self.ca, ma, "nghia_vu")
        self.pid = so.pid
        return self

    async def het_ngay(self) -> None:
        self.moc.append(await _gio(self.p))

    async def ngay(self, i: int) -> tuple[int, int, int]:
        """(doanh thu trong ngày, khách nợ cuối ngày, ví + nhận trước cuối ngày), k."""
        kw = {"clinic_id": CLINIC, "clinic_patient_id": self.pid}
        a, b = self.moc[i - 1], self.moc[i]
        async with self.p.acquire() as conn:
            dt = await doanh_thu_thuan(conn, tu=a, den=b, **kw)
            sd = await so_du(conn, luc=b, **kw)
            lech = await lech_cac_khach(conn, CLINIC, tu=a, den=b)
        assert self.pid not in lech, f"ngày {i} lệch {lech[self.pid]}"
        return dt // K, sd.khach_no // K, (sd.vi + sd.nhan_truoc) // K

    async def dong_giao(self, trang_thai: str, cho_giay: float = 0) -> None:
        """Đặt mọi dòng giao CHƯA XONG của hai sổ về trạng thái ấy."""
        await self.p.execute(
            "UPDATE event_delivery SET status = $2,"
            " processed_at = CASE WHEN $2 = 'DONE' THEN now() END,"
            " next_attempt_at = now() + make_interval(secs => $3)"
            " WHERE consumer = ANY($1::text[]) AND status <> 'DONE'",
            HAI_SO,
            trang_thai,
            cho_giay,
        )

    async def so_dong(self) -> tuple[int, int]:
        return (
            await self.p.fetchval(
                "SELECT count(*) FROM so_doanh_thu WHERE clinic_patient_id = $1::uuid",
                self.pid,
            ),
            await self.p.fetchval(
                "SELECT count(*) FROM so_nghia_vu WHERE clinic_patient_id = $1::uuid",
                self.pid,
            ),
        )


# ── Worker trễ qua ngày ─────────────────────────────────────────────────────


async def test_xong_hom_truoc_thu_giam_hom_sau(pool: asyncpg.Pool) -> None:  # noqa: F811
    s = await So(pool).mo(sa=1200)
    await _lam_xong(pool, s.ca, s.o["sa"])
    await s.het_ngay()
    await _thu_giam(pool, s.ca, s.v, 120_000)
    await s.het_ngay()
    await chay_ben_nhan(pool, *BEN_NHAN)
    assert await s.ngay(1) == (1200, 1200, 0)
    assert await s.ngay(2) == (-120, 0, 0)


async def test_hai_dich_vu_xong_hai_ngay(pool: asyncpg.Pool) -> None:  # noqa: F811
    s = await So(pool).mo(a=1000, b=500)
    await _lam_xong(pool, s.ca, s.o["a"])
    await s.het_ngay()
    await _lam_xong(pool, s.ca, s.o["b"])
    await s.het_ngay()
    await chay_ben_nhan(pool, *BEN_NHAN)
    assert await s.ngay(1) == (1000, 1000, 0)
    assert await s.ngay(2) == (500, 1500, 0)


async def test_xong_roi_hoan_tac_hom_sau(pool: asyncpg.Pool) -> None:  # noqa: F811
    s = await So(pool).mo(sa=1000)
    await _tra(pool, s.ca, s.v)
    await _lam_xong(pool, s.ca, s.o["sa"])
    await s.het_ngay()
    await _hoan_tac_xong(pool, s.ca, s.o["sa"])
    await s.het_ngay()
    await chay_ben_nhan(pool, *BEN_NHAN)
    assert await s.ngay(1) == (1000, 0, 0)
    assert await s.ngay(2) == (-1000, 0, 1000)


async def test_viec_sau_chay_truoc_van_dung_ngay(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Việc hôm trước đang chờ thử lại, việc hôm sau được nhận trước."""
    s = await So(pool).mo(sa=1200)
    await chay_ben_nhan(pool, *BEN_NHAN)
    await _lam_xong(pool, s.ca, s.o["sa"])
    await s.dong_giao("RETRY", cho_giay=3600)
    await s.het_ngay()
    await _thu_giam(pool, s.ca, s.v, 120_000)
    await s.het_ngay()
    await chay_ben_nhan(pool, *BEN_NHAN)
    assert await s.ngay(1) == (1200, 1200, 0)
    assert await s.ngay(2) == (-120, 0, 0)


# ── Việc hỏng hẳn ───────────────────────────────────────────────────────────


async def test_viec_hong_hom_truoc_khong_nhay_sang_ngay_thu(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    s = await So(pool).mo(sa=2000)
    await chay_ben_nhan(pool, *BEN_NHAN)
    await _lam_xong(pool, s.ca, s.o["sa"])
    await s.dong_giao("DEAD")
    await s.het_ngay()
    await _tra(pool, s.ca, s.v)
    await s.het_ngay()
    await chay_ben_nhan(pool, *BEN_NHAN)
    assert await s.ngay(1) == (2000, 2000, 0)
    assert await s.ngay(2) == (0, 0, 0)
    # Người trực cho chạy lại việc hỏng: việc sau đã ghi bù rồi, không ghi lần nữa.
    truoc = await s.so_dong()
    await s.dong_giao("RETRY")
    await chay_ben_nhan(pool, *BEN_NHAN)
    assert await s.so_dong() == truoc


async def test_chay_lai_sau_khi_hong_khong_ghi_trung(pool: asyncpg.Pool) -> None:  # noqa: F811
    s = await So(pool).mo(sa=2000)
    await _lam_xong(pool, s.ca, s.o["sa"])
    await s.dong_giao("DEAD")
    await s.dong_giao("RETRY")
    await chay_ben_nhan(pool, *BEN_NHAN)
    await s.het_ngay()
    assert await s.ngay(1) == (2000, 2000, 0)
    truoc = await s.so_dong()
    # Giao lại lần nữa cả những việc đã ghi (at-least-once): không thêm dòng nào.
    await pool.execute(
        "UPDATE event_delivery d SET status = 'RETRY', processed_at = NULL,"
        "       next_attempt_at = now()"
        "  FROM domain_event e WHERE e.event_id = d.event_id"
        "   AND d.consumer = ANY($1::text[]) AND e.payload->>'visit_id' = $2",
        HAI_SO,
        s.v,
    )
    for ben in HAI_SO:
        while await lam_mot_dong(pool, ben):
            pass
    assert await s.so_dong() == truoc
    assert await s.ngay(1) == (2000, 2000, 0)


async def test_chup_hong_khong_lam_hong_cu_bam(
    pool: asyncpg.Pool,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Câu chụp nổ lỗi SQL giữa giao dịch: cú bấm vẫn xong, sổ vẫn có số."""

    async def _no(conn: asyncpg.Connection, *_: object) -> None:
        await conn.execute("SELECT 1/0")

    s = await So(pool).mo(sa=2000)
    with monkeypatch.context() as m:
        m.setattr("clinicai.events.chup_so.doc_so_du", _no)
        await _lam_xong(pool, s.ca, s.o["sa"])
    await s.het_ngay()
    await chay_ben_nhan(pool, *BEN_NHAN)
    assert await s.ngay(1) == (2000, 2000, 0)


# ── Bấm bừa: worker chạy trễ hết vẫn đúng từng bước ─────────────────────────


async def _that(p: asyncpg.Pool, pid: str) -> tuple[int, int, int, int]:
    """(doanh thu, khách nợ, ví + nhận trước, chờ hoàn) tính thẳng từ nguồn."""
    async with p.acquire() as conn:
        rows = await conn.fetch(
            "SELECT visit_id::text AS v FROM visit WHERE clinic_patient_id = $1::uuid",
            pid,
        )
        luot = [str(r["v"]) for r in rows]
        gia = await gia_tri_cac_luot(conn, CLINIC, luot)
        du = (await doc_so_du(conn, CLINIC, luot, [pid], gia)).values()
    return (
        sum(g for _, g in gia.values()),
        sum(d.khach_no for d in du),
        sum(d.vi + d.nhan_truoc for d in du),
        sum(d.cho_hoan for d in du),
    )


@pytest.mark.parametrize("hat", range(6))
async def test_bam_bua_chay_tre_het_van_dung_tung_buoc(
    pool: asyncpg.Pool,  # noqa: F811
    hat: int,
) -> None:
    """Bấm ngẫu nhiên, KHÔNG chạy worker; ghi số tính thẳng từ nguồn sau mỗi bước.
    Cuối bài mới chạy worker một lần: số của sổ tại từng bước phải bằng số đã ghi."""
    rnd = random.Random(9100 + hat)
    k = Khach(pool, rnd)
    await k.mo()
    dau = await _gio(pool)
    that: list[tuple[datetime, tuple[int, int, int, int]]] = []
    for _ in range(80):
        ten = rnd.choice(sorted(k.nut()))
        try:
            await k.nut()[ten]()
        except (ClinicAIBaseException, AssertionError):
            continue  # nút không bấm được lúc này
        k.nhat_ky.append(ten)
        that.append((await _gio(pool), await _that(pool, k.pid)))
        if len(that) >= 12:
            break
    assert len(that) >= 6, f"hạt {hat}: bấm được quá ít {k.nhat_ky}"
    await chay_ben_nhan(pool, *BEN_NHAN)
    kw = {"clinic_id": CLINIC, "clinic_patient_id": k.pid}
    for i, (den, mong) in enumerate(that):
        async with pool.acquire() as conn:
            dt = await doanh_thu_thuan(conn, tu=dau, den=den, **kw)
            x = await so_du(conn, luc=den, **kw)
        so = (dt, x.khach_no, x.vi + x.nhan_truoc, x.cho_hoan)
        assert so == mong, f"hạt {hat} bước {i}: {k.nhat_ky[: i + 1]}"
