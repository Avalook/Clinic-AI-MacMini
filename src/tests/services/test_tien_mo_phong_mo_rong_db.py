"""BẤM NGẪU NHIÊN, thêm các nút mà ``test_mo_phong_ba_so_db`` chưa có (24/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_tien_mo_phong_mo_rong_db.py
    MO_PHONG_RONG_HAT=100-139 scripts/test-nhanh.sh …      (thêm hạt khác)

Nút thêm: hoàn theo dòng (cả dịch vụ đã làm, cả nửa dòng), thu ngân hoàn tiền thừa,
phiếu hoàn chuyển khoản hỏng / bị huỷ, đặt lại món đã bỏ, trả trộn tiền mặt + chuyển
khoản, đổi hình thức; và HAI NGƯỜI bấm cùng lúc. Ngoài các phép so của bộ cũ còn so:

  - tiền vào ròng tính thẳng từ phiếu, gồm tiền mặt của phiếu trả trộn đang chờ;
  - tổng tệp hoá đơn: không quá tiền khách đã đưa trừ tiền đã trả lại, và phần chưa
    lên tệp không quá số còn trong ví.

Hoàn CHUYỂN KHOẢN cho dịch vụ đã làm không nằm trong nút: lỗi F3, quy tắc chưa chốt
(``test_tien_loi_da_bao_2412_db.py``).
"""

# ruff: noqa: F811 — fixture pool được import từ bộ test đang có.

from __future__ import annotations

import asyncio
import os
import random
from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Any

import asyncpg
import pytest

from clinicai.core.exceptions import ClinicAIBaseException
from clinicai.services.bill_service import hoa_don_con_no
from clinicai.services.doi_hinh_thuc_service import DoiHinhThucService
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.payment_service import PaymentService
from clinicai.services.so_sua_chi_dinh_service import SoSuaChiDinhService
from clinicai.services.tai_chinh.vi import vi_kha_dung
from tests.services.test_check_in_lai_sau_hoan_tac_db import CLINIC, pool  # noqa: F401
from tests.services.test_mo_phong_ba_so_db import Khach, _so_lieu
from tests.services.test_mo_phong_dong_tien_db import _ve
from tests.services.test_tai_chinh_kb_dich_vu_db import _lam_truoc_thu_sau  # noqa: F401
from tests.services.test_tai_chinh_sua_loi_2312_db import _tep
from tests.services.test_thu_tien_xep_phong_mang_sang_db import _khoa
from tests.tai_chinh_kb import BEN_NHAN, _gio, chay_ben_nhan, lech_cac_khach

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000
SO_BUOC = 18

#: Tiền khách đã đưa − đã trả lại, đọc thẳng phiếu (không gọi hàm của sổ).
_TIEN_SQL = """
SELECT coalesce((SELECT sum(amount) FROM payment_cycle c JOIN visit v USING (visit_id)
                  WHERE v.clinic_patient_id = $1::uuid AND c.status = 'PAID'
                    AND c.method <> 'VI'), 0)
     + coalesce((SELECT sum(p.so_tien) FROM payment_cycle_phan p
                  JOIN payment_cycle c ON c.payment_cycle_id = p.cycle_id
                  JOIN visit v USING (visit_id)
                 WHERE v.clinic_patient_id = $1::uuid
                   AND c.status = 'PENDING_VERIFICATION'
                   AND p.hinh_thuc = 'CASH'), 0)
     - coalesce((SELECT sum(r.amount) FROM payment_refund r
                   JOIN visit v USING (visit_id)
                 WHERE v.clinic_patient_id = $1::uuid AND r.status = 'COMPLETED'), 0)
"""

#: Dịch vụ đã làm xong: đã thu thì tiền trên phiếu còn hiệu lực − đã hoàn + còn thiếu,
#: chưa thu thì bảng giá.
_DOANH_THU_SQL = """
WITH xong AS (
    SELECT o.id::text AS id, p.unit_price
      FROM service_order o
      JOIN visit v ON v.visit_id = o.visit_id
      JOIN service_price p
        ON p.clinic_id = o.clinic_id AND p.service_code = o.service_code
     WHERE v.clinic_patient_id = $1::uuid AND o.execution_status = 'COMPLETED'
), tien AS (
    SELECT b.source_id AS id, sum(b.line_total - coalesce((
               SELECT sum(l.amount) FROM payment_refund_line l
                 JOIN payment_refund r ON r.refund_id = l.refund_id
                WHERE l.payment_bill_line_id = b.id
                  AND r.status IN ('PENDING', 'COMPLETED')), 0)) AS thu
      FROM payment_bill_line b
      JOIN payment_cycle c ON c.payment_cycle_id = b.payment_cycle_id
     WHERE b.source_type = 'service_order'
       AND c.status IN ('PAID', 'PENDING_VERIFICATION')
       AND b.source_id IN (SELECT id FROM xong)
     GROUP BY b.source_id
)
SELECT coalesce(sum(CASE WHEN t.id IS NULL THEN x.unit_price
                         ELSE t.thu + coalesce(ct.con_no, 0) END), 0)
  FROM xong x LEFT JOIN tien t USING (id)
  LEFT JOIN (SELECT source_id AS id, sum(con_no) AS con_no
               FROM payment_dong_con_thieu WHERE source_type = 'service_order'
              GROUP BY source_id) ct USING (id)
"""


class KhachRong(Khach):
    """Thêm nút vào ``Khach``."""

    async def _phieu(self, status: str = "PAID") -> tuple[str, str]:
        rows = await self.p.fetch(
            "SELECT c.payment_cycle_id::text AS id, c.visit_id::text AS v"
            "  FROM payment_cycle c JOIN visit v USING (visit_id)"
            " WHERE v.clinic_patient_id = $1::uuid AND c.status = $2"
            " ORDER BY c.created_at, c.payment_cycle_id",
            self.pid,
            status,
        )
        assert rows
        r = self.rnd.choice(rows)
        return str(r["id"]), str(r["v"])

    async def _hoan_dong(self) -> None:
        cid, v = await self._phieu()
        dong = await self.p.fetch(
            "SELECT id::text AS id, quantity FROM payment_bill_line"
            " WHERE payment_cycle_id = $1::uuid AND line_total > 0 ORDER BY id",
            cid,
        )
        assert dong
        d = self.rnd.choice(dong)
        phan = self.rnd.choice([Decimal(1), Decimal(1), Decimal("0.5")])
        await HoanTienService(self.p).tao(
            identity=self.ca.thu_ngan,
            payment_cycle_id=cid,
            visit_id=v,
            kind="dich_vu",
            dong=[{"payment_bill_line_id": d["id"], "so_luong": d["quantity"] * phan}],
            method="CASH",
            reason="Khách không hài lòng",
        )

    async def _hoan_thua(self) -> None:
        kq = await HoanTienService(self.p).hoan_tien_thua(
            identity=self.ca.thu_ngan,
            visit_id=self._v(),
            method=self.rnd.choice([None, "CASH", "TRANSFER", "TRANSFER"]),
        )
        assert not kq.get("already")  # không có gì để hoàn: không tính là một bước

    async def _ve_neu_mo(self) -> None:
        v = self._v()
        assert await self.p.fetchval(
            "SELECT closed_at IS NULL FROM visit WHERE visit_id = $1::uuid", v
        )
        await _ve(self.p, self.ca, v)

    async def _tra_het_vi(self) -> None:
        """Trả bằng ví ở lượt còn thiếu, đúng số ví có (hoặc đủ hoá đơn nếu ví dư)."""
        async with self.p.acquire() as conn:
            vi = await vi_kha_dung(conn, CLINIC, self.pid)
            con = {
                v: int((await hoa_don_con_no(conn, clinic_id=CLINIC, visit_id=v)).tong)
                for v in self.luot
            }
        thieu = [v for v, t in con.items() if t > 0]
        assert vi > 0 and thieu
        v = self.rnd.choice(thieu)
        await PaymentService(self.p).record_payment(
            visit_id=v,
            kind="dich_vu",
            amount=None,
            clinic_patient_id=None,
            identity=self.ca.thu_ngan,
            method="VI",
            idempotency_key=_khoa(),
            thuc_thu=min(vi, con[v]),
        )

    async def _hoan_cho(self) -> str:
        r = await self.p.fetchval(
            "SELECT refund_id::text FROM payment_refund JOIN visit USING (visit_id)"
            " WHERE clinic_patient_id = $1::uuid AND payment_refund.status = 'PENDING'"
            " LIMIT 1",
            self.pid,
        )
        assert r is not None
        return str(r)

    async def _chi_hoan(self) -> None:
        await HoanTienService(self.p).xac_nhan(
            identity=self.ca.thu_ngan,
            refund_id=await self._hoan_cho(),
            reference="FT99887",
        )

    async def _dong_hoan(self) -> None:
        await HoanTienService(self.p).dong(
            identity=self.ca.thu_ngan,
            refund_id=await self._hoan_cho(),
            trang_thai=self.rnd.choice(["FAILED", "CANCELLED"]),
            reason="Sai số tài khoản",
        )

    async def _dat_lai(self) -> None:
        s = await self.p.fetchval(
            "SELECT id::text FROM so_sua_chi_dinh WHERE visit_id = $1::uuid"
            " AND hanh_dong = 'BO' AND hoan_tac_luc IS NULL"
            " AND service_order_id IS NOT NULL LIMIT 1",
            self._v(),
        )
        assert s is not None
        await SoSuaChiDinhService(self.p).hoan_tac(
            so_id=str(s), identity=self.ca.bac_si, ly_do="Khách làm lại"
        )

    async def _tra_tron(self) -> None:
        v = self._v()
        async with self.p.acquire() as conn:
            hd = await hoa_don_con_no(conn, clinic_id=CLINIC, visit_id=v)
        tong = int(hd.tong)
        assert tong >= 2 * K
        tm = tong // 3
        await PaymentService(self.p).record_payment(
            visit_id=v,
            kind="dich_vu",
            amount=None,
            clinic_patient_id=None,
            identity=self.ca.thu_ngan,
            method="TRANSFER",
            bill_revision=hd.revision,
            idempotency_key=_khoa(),
            phan=[
                {"hinh_thuc": "CASH", "so_tien": tm, "khach_dua": tm},
                {"hinh_thuc": "TRANSFER", "so_tien": tong - tm},
            ],
        )

    async def _doi_hinh_thuc(self) -> None:
        cid, _v = await self._phieu()
        await DoiHinhThucService(self.p).doi(
            identity=self.ca.thu_ngan,
            payment_cycle_id=cid,
            hinh_thuc=self.rnd.choice(["CASH", "TRANSFER"]),
        )

    def nut(self) -> dict[str, Callable[[], Awaitable[Any]]]:
        cu = super().nut()
        return {
            **cu,
            "ve": self._ve_neu_mo,
            "tra_het_vi": self._tra_het_vi,
            "tra_het_vi_2": self._tra_het_vi,
            "tra_het_vi_3": self._tra_het_vi,
            "chi_hoan": self._chi_hoan,
            "chi_hoan_2": self._chi_hoan,
            "ck_giam_gia": lambda: self._thu(
                "TRANSFER",
                discount_type="AMOUNT",
                discount_value=40_000,
                discount_reason="Khách quen",
            ),
            "hoan_dong": self._hoan_dong,
            "hoan_dong_2": self._hoan_dong,
            "hoan_thua": self._hoan_thua,
            "dong_hoan": self._dong_hoan,
            "dat_lai": self._dat_lai,
            "tra_tron": self._tra_tron,
            "doi_hinh_thuc": self._doi_hinh_thuc,
        }


async def _kiem(k: KhachRong, tu: Any, den: Any) -> list[str]:
    tien, dt, du = await _so_lieu(k.p, k.pid, tu, den)
    that_tien = int(await k.p.fetchval(_TIEN_SQL, k.pid))
    that_dt = int(await k.p.fetchval(_DOANH_THU_SQL, k.pid))
    async with k.p.acquire() as conn:
        lech = await lech_cac_khach(conn, CLINIC, tu=tu, den=den)
    quay = await k.quay_doi()
    loi = []
    if tien != that_tien:
        loi.append(f"tiền sổ {tien:,} ≠ phiếu {that_tien:,}")
    if dt != that_dt:
        loi.append(f"doanh thu sổ {dt:,} ≠ dịch vụ đã làm {that_dt:,}")
    if k.pid in lech:
        loi.append(f"không cân, lệch {lech[k.pid]:,}")
    if min(du.vi, du.nhan_truoc, du.cho_hoan, du.khach_no, du.no_da_xoa) < 0:
        loi.append(f"số dư âm {du}")
    if du.khach_no != quay:
        loi.append(f"nợ sổ {du.khach_no:,} ≠ quầy đòi {quay:,}")
    return loi


async def _kiem_tep(k: KhachRong, den: Any, dau: Any) -> list[str]:
    """Tệp hoá đơn so với tiền thật. Bỏ qua hai ca đã biết: hoàn tiền trên phiếu Ví;
    và vừa dùng ví, vừa gửi ví, vừa rút / huỷ (``test_tep_hoa_don_hoan_vi_db``)."""
    if await k.p.fetchval(
        "SELECT bool_or(c.method = 'VI' AND r.refund_id IS NOT NULL)"
        "    OR (bool_or(c.method = 'VI') AND bool_or(c.gui_vi > 0)"
        "        AND bool_or(r.refund_id IS NOT NULL OR c.status = 'VOIDED'))"
        "  FROM payment_cycle c JOIN visit v USING (visit_id)"
        "  LEFT JOIN payment_refund r ON r.payment_cycle_id = c.payment_cycle_id"
        "   AND r.status IN ('PENDING', 'COMPLETED')"
        " WHERE v.clinic_patient_id = $1::uuid AND c.status IN ('PAID', 'VOIDED')",
        k.pid,
    ):
        return []
    tien, _dt, du = await _so_lieu(k.p, k.pid, dau, den)
    # Phiếu trả trộn đang chờ: tiền mặt đã cầm nhưng phiếu chưa xong nên chưa có tệp.
    cho = int(
        await k.p.fetchval(
            "SELECT coalesce(sum(p.so_tien), 0) FROM payment_cycle_phan p"
            " JOIN payment_cycle c ON c.payment_cycle_id = p.cycle_id"
            " JOIN visit v USING (visit_id) WHERE v.clinic_patient_id = $1::uuid"
            " AND c.status = 'PENDING_VERIFICATION' AND p.hinh_thuc = 'CASH'",
            k.pid,
        )
    )
    tep = sum((await _tep(k.p, k.ca, list(k.luot))).values())
    chua = tien - cho - tep
    if not 0 <= chua <= du.vi + du.cho_hoan:
        return [f"tệp hoá đơn {tep:,}, tiền ròng {tien - cho:,}, ví {du.vi:,}"]
    return []


def _hat() -> list[int]:
    a, _, b = os.environ.get("MO_PHONG_RONG_HAT", "0-5").partition("-")
    return list(range(int(a), int(b or a) + 1))


async def _chay(pool: asyncpg.Pool, hat: int, cung_luc: bool) -> None:
    rnd = random.Random((90_000 if cung_luc else 30_000) + hat)
    k = KhachRong(pool, rnd)
    await k.mo()
    dau = await _gio(pool)
    chup: list[tuple[Any, tuple[Any, ...]]] = []
    thu = 0
    while len(k.nhat_ky) < SO_BUOC and thu < SO_BUOC * 8:
        thu += 1
        so = 2 if cung_luc and rnd.random() < 0.7 else 1
        ten = [rnd.choice(sorted(k.nut())) for _ in range(so)]
        kq = await asyncio.gather(*(k.nut()[t]() for t in ten), return_exceptions=True)
        ok = []
        for t, e in zip(ten, kq, strict=True):
            if e is None or not isinstance(e, BaseException):
                ok.append(t)
            elif not isinstance(e, (ClinicAIBaseException, AssertionError)):
                if cung_luc and isinstance(e, asyncpg.DeadlockDetectedError):
                    print("KHOA_CHEO", hat, ten)
                    continue  # giao dịch huỷ trọn, người dùng bấm lại
                raise AssertionError(f"hạt {hat}: {k.nhat_ky} + {ten}: {e!r}") from e
        if not ok:
            continue
        k.nhat_ky.append("+".join(ok))
        await chay_ben_nhan(pool, *BEN_NHAN)
        den = await _gio(pool)
        loi = await _kiem(k, dau, den) + await _kiem_tep(k, den, dau)
        assert not loi, f"hạt {hat}: {' → '.join(k.nhat_ky)} ⇒ {'; '.join(loi)}"
        chup.append((den, await _so_lieu(pool, k.pid, dau, den)))
    assert len(k.nhat_ky) >= SO_BUOC // 2, f"hạt {hat}: bấm được quá ít {k.nhat_ky}"
    print("NHAT_KY", " ".join(k.nhat_ky))
    for den, cu in chup:
        assert await _so_lieu(pool, k.pid, dau, den) == cu, f"hạt {hat}: ngày cũ đổi số"


@pytest.mark.parametrize("hat", _hat())
async def test_bam_bua_nut_mo_rong(pool: asyncpg.Pool, hat: int) -> None:
    await _chay(pool, hat, cung_luc=False)


@pytest.mark.parametrize("hat", _hat())
async def test_hai_nguoi_bam_cung_luc(pool: asyncpg.Pool, hat: int) -> None:
    await _chay(pool, hat, cung_luc=True)
