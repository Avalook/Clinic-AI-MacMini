"""BẤM NGẪU NHIÊN phần tiền THUỐC: thu, giao, khách trả thuốc, hoàn, huỷ (24/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_tien_mo_phong_thuoc_db.py
    MO_PHONG_THUOC_HAT=100-139 scripts/test-nhanh.sh …      (thêm hạt khác)

Một khách, một dòng 5 viên × 100.000đ. Sau từng cú bấm so sổ với số tính thẳng từ
phiếu: tiền vào ròng; doanh thu = tiền dòng thuốc − phần lớn hơn của (đã hoàn, khách đã
trả ở kho); phương trình cân; không số dư nào âm; khách không nhận lại quá số đã đưa.

Hoàn CHUYỂN KHOẢN không có trong nút: lỗi F3, quy tắc chưa chốt.
"""

# ruff: noqa: F811 — fixture q / co được import từ CP1 / G7.

from __future__ import annotations

import asyncio
import os
import random
from collections.abc import Awaitable, Callable
from typing import Any

import asyncpg
import pytest

from clinicai.core.exceptions import ClinicAIBaseException
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.pharmacy_service import PharmacyService
from tests.services.test_khach_tra_thuoc_db import _hoan_tac, _tra
from tests.services.test_kho_quay_db import Co, _don, _nhap_kho, co  # noqa: F401
from tests.services.test_luot_kham_service_db import CLINIC
from tests.services.test_mo_phong_ba_so_db import _so_lieu
from tests.services.test_tien_thuoc_cp1_db import q  # noqa: F401
from tests.services.test_tien_thuoc_cp3_db import _huy_phieu, _thu, _xac_minh
from tests.services.test_tien_thuoc_cp5_db import _hoan
from tests.tai_chinh_kb import BEN_NHAN, _gio, chay_ben_nhan, lech_cac_khach

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

SO_BUOC = 14

_THAT_SQL = """
WITH dong AS (
    SELECT c.status, c.amount, b.line_total,
           coalesce((SELECT sum(l.amount) FROM payment_refund_line l
                       JOIN payment_refund r ON r.refund_id = l.refund_id
                      WHERE l.payment_bill_line_id = b.id
                        AND r.status = 'COMPLETED'), 0) AS hoan,
           coalesce((SELECT sum(t.so_tien) FROM tien_hoan_thuoc t
                      WHERE t.payment_bill_line_id = b.id), 0) AS tra
      FROM payment_cycle c JOIN payment_bill_line b USING (payment_cycle_id)
     WHERE c.visit_id = $1::uuid AND c.kind = 'thuoc'
)
SELECT coalesce(sum(amount - hoan) FILTER (WHERE status = 'PAID'), 0)::bigint AS tien,
       coalesce(sum(line_total - greatest(hoan, tra))
                FILTER (WHERE status IN ('PAID', 'PENDING_VERIFICATION')), 0)::bigint
           AS dt
  FROM dong
"""


#: Tồn mọi nơi cộng lại; và số còn ở tay khách = đã giao − đã đảo − khách đã trả.
_TON_SQL = """
SELECT (SELECT sum(x.quantity) FROM inventory_txn x
          JOIN drug_batch b ON b.id = x.drug_batch_id
         WHERE b.drug_catalog_id = $2::uuid)::int AS ton,
       (SELECT coalesce(sum(-d.quantity - so_da_tra(d.clinic_id, d.id)), 0)
          FROM inventory_txn d
         WHERE d.ref_id = $1::uuid AND d.txn_type = 'DISPENSE'
           AND NOT EXISTS (SELECT 1 FROM inventory_txn x
                            WHERE x.reverses_txn_id = d.id
                              AND x.txn_type = 'DISPENSE_REVERSAL'))::int AS khach_giu
"""


@pytest.fixture(autouse=True)
def _giao_tay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "0")
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0")


class KhachThuoc:
    def __init__(self, co: Co, rnd: random.Random):
        self.co, self.p, self.rnd = co, co.q.pool, rnd
        self.rx = self.lo = self.pid = self.thuoc = ""
        self.phieu_tra: list[str] = []
        self.nhat_ky: list[str] = []

    async def mo(self) -> None:
        self.rx, drug = await _don(self.co, 5)
        self.thuoc = drug
        await self.p.execute(
            "UPDATE drug_catalog SET unit_price = 100000 WHERE id = $1::uuid", drug
        )
        self.lo = await _nhap_kho(self.co, drug, 50)
        self.pid = str(
            await self.p.fetchval(
                "SELECT clinic_patient_id FROM visit WHERE visit_id = $1::uuid",
                self.co.q.visit_id,
            )
        )

    async def _lan(self, status: str) -> str:
        v = await self.p.fetchval(
            "SELECT payment_cycle_id::text FROM payment_cycle WHERE visit_id = $1::uuid"
            " AND kind = 'thuoc' AND status = $2 ORDER BY created_at DESC LIMIT 1",
            self.co.q.visit_id,
            status,
        )
        assert v is not None
        return str(v)

    async def _giao(self) -> None:
        await PharmacyService(self.p).cap_phat(
            identity=self.co.ds,
            prescription_id=self.rx,
            drug_batch_id=self.lo,
            so_luong=self.rnd.choice([2, 3, 5]),
        )

    async def _khach_tra(self) -> None:
        txn = await self.p.fetch(
            "SELECT id::text AS id FROM inventory_txn WHERE ref_id = $1::uuid"
            " AND txn_type = 'DISPENSE' ORDER BY id",
            self.rx,
        )
        assert txn
        kq = await _tra(
            self.co,
            {"txn": self.rnd.choice(txn)["id"], "khach": self.pid},
            self.rnd.choice([1, 2, 3]),
        )
        self.phieu_tra.append(str(kq["id"]))

    async def _tra_nham(self) -> None:
        assert self.phieu_tra
        await _hoan_tac(self.co, self.rnd.choice(self.phieu_tra))

    async def _hoan(self) -> None:
        n = self.rnd.choice([1, 2, 3, 5])
        await _hoan(self.co.q, await self._lan("PAID"), n)

    def nut(self) -> dict[str, Callable[[], Awaitable[Any]]]:
        q_ = self.co.q

        async def xac_minh() -> None:
            await _xac_minh(q_, await self._lan("PENDING_VERIFICATION"))

        async def huy() -> None:
            await _huy_phieu(q_, await self._lan("PAID"))

        return {
            "thu": lambda: _thu(q_),
            "thu_2": lambda: _thu(q_),
            "ck": lambda: _thu(q_, "TRANSFER"),
            "xac_minh": xac_minh,
            "giao": self._giao,
            "giao_2": self._giao,
            "khach_tra": self._khach_tra,
            "khach_tra_2": self._khach_tra,
            "tra_nham": self._tra_nham,
            "hoan": self._hoan,
            "hoan_2": self._hoan,
            "huy": huy,
        }


async def _kiem(k: KhachThuoc, tu: Any, den: Any) -> list[str]:
    tien, dt, du = await _so_lieu(k.p, k.pid, tu, den)
    that = await k.p.fetchrow(_THAT_SQL, k.co.q.visit_id)
    assert that is not None
    async with k.p.acquire() as conn:
        lech = await lech_cac_khach(conn, CLINIC, tu=tu, den=den)
    loi = []
    kho = await k.p.fetchrow(_TON_SQL, k.rx, k.thuoc)
    assert kho is not None
    if kho["ton"] + kho["khach_giu"] != 50:
        loi.append(f"tồn {kho['ton']} + khách giữ {kho['khach_giu']} ≠ 50 viên nhập")
    if tien != that["tien"]:
        loi.append(f"tiền sổ {tien:,} ≠ phiếu {that['tien']:,}")
    if dt != that["dt"]:
        loi.append(f"doanh thu sổ {dt:,} ≠ thuốc khách giữ {that['dt']:,}")
    if k.pid in lech:
        loi.append(f"không cân, lệch {lech[k.pid]:,}")
    if min(tien, du.vi, du.nhan_truoc, du.cho_hoan, du.khach_no) < 0:
        loi.append(f"số âm: tiền {tien:,}, {du}")
    return loi


def _hat() -> list[int]:
    a, _, b = os.environ.get("MO_PHONG_THUOC_HAT", "0-5").partition("-")
    return list(range(int(a), int(b or a) + 1))


@pytest.mark.parametrize("cung_luc", [False, True], ids=["mot-nguoi", "hai-nguoi"])
@pytest.mark.parametrize("hat", _hat())
async def test_bam_bua_tien_thuoc(co: Co, hat: int, cung_luc: bool) -> None:
    rnd = random.Random((70_000 if cung_luc else 50_000) + hat)
    k = KhachThuoc(co, rnd)
    dau = await _gio(co.q.pool)
    await k.mo()
    thu = 0
    while len(k.nhat_ky) < SO_BUOC and thu < SO_BUOC * 8:
        thu += 1
        ten = [rnd.choice(sorted(k.nut())) for _ in range(2 if cung_luc else 1)]
        kq = await asyncio.gather(*(k.nut()[t]() for t in ten), return_exceptions=True)
        ok = []
        for t, e in zip(ten, kq, strict=True):
            if not isinstance(e, BaseException):
                ok.append(t)
            elif not isinstance(e, (ClinicAIBaseException, AssertionError)):
                if isinstance(e, asyncpg.DeadlockDetectedError):
                    print("KHOA_CHEO", hat, ten)
                    continue
                raise AssertionError(f"hạt {hat}: {k.nhat_ky} + {ten}: {e!r}") from e
        if not ok:
            continue
        k.nhat_ky.append("+".join(ok))
        await chay_ben_nhan(co.q.pool, *BEN_NHAN)
        loi = await _kiem(k, dau, await _gio(co.q.pool))
        assert not loi, f"hạt {hat}: {' → '.join(k.nhat_ky)} ⇒ {'; '.join(loi)}"
    print("NHAT_KY", " ".join(k.nhat_ky))


@pytest.mark.xfail(
    strict=True,
    reason="F3: hoàn chuyển khoản giảm doanh thu ngày LẬP hay ngày CHI — chưa ai chốt.",
)
async def test_f3_hoan_thuoc_chuyen_khoan_moi_ngay_phai_can(co: Co) -> None:
    """Ngày 1 thu 500k và giao. Ngày 2 quầy lập phiếu hoàn chuyển khoản 2 viên (khách
    chưa trả thuốc ở kho). Ngày 3 tiền đi. Mỗi ngày cũng phải cân."""
    pool = co.q.pool
    k = KhachThuoc(co, random.Random(0))
    k.rnd.choice = lambda ds: ds[-1]  # type: ignore[assignment,method-assign]
    moc = [await _gio(pool)]
    await k.mo()
    await _thu(co.q)
    await k._giao()
    await chay_ben_nhan(pool, *BEN_NHAN)
    moc.append(await _gio(pool))
    kq = await _hoan(co.q, await k._lan("PAID"), 2, "TRANSFER")
    await chay_ben_nhan(pool, *BEN_NHAN)
    moc.append(await _gio(pool))
    await HoanTienService(pool).xac_nhan(
        identity=co.q.thu_ngan, refund_id=kq["refund_id"], reference="FT12345"
    )
    await chay_ben_nhan(pool, *BEN_NHAN)
    moc.append(await _gio(pool))
    lech = []
    for tu, den in zip(moc, moc[1:], strict=False):
        tien, dt, _ = await _so_lieu(pool, k.pid, tu, den)
        async with pool.acquire() as conn:
            sai = (await lech_cac_khach(conn, CLINIC, tu=tu, den=den)).get(k.pid, 0)
        print("F3_THUOC", tien, dt, sai)
        lech.append(sai)
    assert lech == [0, 0, 0]
