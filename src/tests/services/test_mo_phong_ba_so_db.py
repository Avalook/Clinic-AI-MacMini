"""BẤM NGẪU NHIÊN MỌI NÚT TIỀN — ba sổ phải cân sau TỪNG cú bấm (22/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_mo_phong_ba_so_db.py
    MO_PHONG_HAT=100-139 scripts/test-nhanh.sh …      (thêm hạt khác)

Một khách, tối đa ba lượt, mỗi lượt ba dịch vụ. Mỗi bước chọn bừa một nút: trả đủ /
thiếu / dư, chuyển khoản, trả bằng ví, giảm giá, huỷ phiếu, làm xong, hoàn tác xong,
không làm, hoàn ví một phần, xoá nợ, khôi phục, cho về, khám lượt mới. Nút không hợp
lệ thì máy từ chối bằng câu lỗi nghiệp vụ; lỗi khác làm bài đỏ. Sau mỗi bước so sổ với
số tính THẲNG từ phiếu và dịch vụ (không gọi hàm của sổ):

  1. tiền vào ròng = phiếu đã thu − huỷ − hoàn đã chi;
  2. doanh thu     = giá dịch vụ đã làm xong − giảm giá của chúng;
  3. phương trình cân của khách khép;   4. ví không âm;
  5. khách nợ trong sổ = số quầy đang đòi cho dịch vụ đã làm;
  6. cuối bài, đọc lại từng bước cũ: số không đổi.
"""

from __future__ import annotations

import os
import random
from collections.abc import Awaitable, Callable
from typing import Any

import asyncpg
import pytest

from clinicai.api.identity import StaffIdentity
from clinicai.core.exceptions import ClinicAIBaseException
from clinicai.services.bill_service import hoa_don_con_no, hoa_don_con_no_lo
from clinicai.services.hoan_tien_service import HoanTienService
from clinicai.services.payment_service import PaymentService
from clinicai.services.tai_chinh.doc.doanh_thu import doanh_thu_thuan
from clinicai.services.tai_chinh.doc.dong_tien import thuc_thu_rong
from clinicai.services.tai_chinh.ghi.xu_ly_no import hoan_vi, khoi_phuc_no, xoa_no
from tests.services.test_check_in_lai_sau_hoan_tac_db import (  # noqa: F401
    CLINIC,
    pool,
)
from tests.services.test_mo_phong_dong_tien_db import (
    _huy_cho,
    _huy_phieu,
    _lam_xong,
    _lan_thu,
    _ve,
)
from tests.services.test_tai_chinh_kb_dich_vu_db import (  # noqa: F401
    _bo,
    _ca,
    _chi_dinh,
    _hoan_tac_xong,
    _lam_truoc_thu_sau,
    _luot,
    _xac_minh,
    _xong_lai,
)
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca, _check_in, _khoa
from tests.services.test_xu_ly_no_db import _quan_ly
from tests.tai_chinh_kb import BEN_NHAN, _gio, chay_ben_nhan, lech_cac_khach, so_du

pytestmark = [pytest.mark.db, pytest.mark.asyncio]

K = 1000
SO_BUOC = 16

_TIEN_SQL = """
SELECT coalesce((SELECT sum(amount) FROM payment_cycle c
                  JOIN visit v USING (visit_id)
                 WHERE v.clinic_patient_id = $1::uuid AND c.status = 'PAID'
                   AND c.method <> 'VI'), 0)
     - coalesce((SELECT sum(r.amount) FROM payment_refund r
                  JOIN visit v USING (visit_id)
                 WHERE v.clinic_patient_id = $1::uuid AND r.status = 'COMPLETED'), 0)
"""
# Giá dịch vụ đã làm xong, trừ giảm giá trên phiếu còn hiệu lực của đúng dịch vụ ấy.
_DOANH_THU_SQL = """
SELECT coalesce(sum(p.unit_price - coalesce((
           SELECT sum(b.discount_allocated) FROM payment_bill_line b
             JOIN payment_cycle c ON c.payment_cycle_id = b.payment_cycle_id
            WHERE b.source_id = o.id::text AND b.source_type = 'service_order'
              AND c.status IN ('PAID', 'PENDING_VERIFICATION')), 0)), 0)
  FROM service_order o
  JOIN visit v ON v.visit_id = o.visit_id
  JOIN service_price p ON p.clinic_id = o.clinic_id AND p.service_code = o.service_code
 WHERE v.clinic_patient_id = $1::uuid AND o.execution_status = 'COMPLETED'
"""


class Khach:
    """Một khách và mọi nút tiền bấm được cho khách ấy."""

    def __init__(self, p: asyncpg.Pool, rnd: random.Random):
        self.p, self.rnd = p, rnd
        self.ca: Ca
        self.ql: StaffIdentity
        self.pid = ""
        self.ma: dict[str, str] = {}
        self.luot: dict[str, list[str]] = {}
        self.nhat_ky: list[str] = []

    async def mo(self) -> None:
        gia = {t: self.rnd.choice([150, 299, 500, 1080, 2000]) for t in "abc"}
        self.ca, self.ma = await _ca(self.p, **gia)
        v, o, so = await _luot(self.p, self.ca, self.ma, "nghia_vu")
        self.pid, self.luot[v] = so.pid, list(o.values())
        self.ql = await _quan_ly(self.p, self.ca)

    def _v(self) -> str:
        return self.rnd.choice(list(self.luot))

    def _o(self) -> str:
        return self.rnd.choice([o for ds in self.luot.values() for o in ds])

    async def _thu(self, method: str, he_so: float | None = None, **them: Any) -> None:
        v = self._v()
        async with self.p.acquire() as conn:
            hd = await hoa_don_con_no(conn, clinic_id=CLINIC, visit_id=v)
        tong = int(hd.tong)
        await PaymentService(self.p).record_payment(
            visit_id=v,
            kind="dich_vu",
            amount=None,
            clinic_patient_id=None,
            identity=self.ca.thu_ngan,
            method=method,
            bill_revision=hd.revision,
            idempotency_key=_khoa(),
            thuc_thu=None if he_so is None else max(1, int(tong * he_so)),
            **them,
        )

    async def _xac_minh_ck(self) -> None:
        v = self._v()
        cid = await _lan_thu(self.p, v, "PENDING_VERIFICATION")
        assert cid is not None
        await _xac_minh(self.p, self.ca, v, cid)

    async def _hoan_vi(self) -> None:
        # Số lẻ có chủ ý: đổi tiền ra số lượng dòng không được lệch một đồng.
        n = self.rnd.choice([None, 50 * K, 123_457, 400 * K])
        ht = self.rnd.choice(["CASH", "TRANSFER"])
        await hoan_vi(
            self.p,
            self.ql,
            visit_id=self._v(),
            ly_do="Khách xin lại",
            method=ht,
            so_tien=n,
        )

    async def _xac_nhan_hoan(self) -> None:
        r = await self.p.fetchval(
            "SELECT refund_id::text FROM payment_refund WHERE visit_id = $1::uuid"
            " AND status = 'PENDING' LIMIT 1",
            self._v(),
        )
        assert r is not None
        await HoanTienService(self.p).xac_nhan(
            identity=self.ca.thu_ngan, refund_id=str(r), reference="FT99887"
        )

    async def _khoi_phuc(self) -> None:
        x = await self.p.fetchval(
            "SELECT id::text FROM xoa_no WHERE clinic_patient_id = $1::uuid"
            " AND khoi_phuc_luc IS NULL LIMIT 1",
            self.pid,
        )
        assert x is not None
        await khoi_phuc_no(self.p, self.ql, xoa_no_id=x, ly_do="Khách gọi lại nhận nợ")

    async def _xong_lai(self) -> None:
        o = self._o()
        assert await self.p.fetchval(
            "SELECT count(*) FROM service_execution_attempt"
            " WHERE service_order_id = $1::uuid",
            o,
        )
        await _xong_lai(self.p, self.ca, o)

    async def _luot_moi(self) -> None:
        assert len(self.luot) < 3
        v = await _check_in(self.p, self.ca, self.pid, self.ca.loai_kham)
        # Khách còn lượt đang mở thì lượt mới chưa có phiên khám để chỉ định.
        assert await self.p.fetchval(
            "SELECT count(*) FROM consultation WHERE visit_id = $1::uuid", v
        )
        o = await _chi_dinh(self.p, self.ca, v, list(self.ma.values()))
        self.luot[v] = list(o.values())

    def nut(self) -> dict[str, Callable[[], Awaitable[Any]]]:
        p, ca, r = self.p, self.ca, self.rnd
        giam: dict[str, Any] = {
            "discount_type": "AMOUNT",
            "discount_reason": "Khách quen",
        }
        return {
            "tra_du_tm": lambda: self._thu("CASH"),
            "tra_thieu": lambda: self._thu("CASH", r.choice([0.3, 0.5, 0.75])),
            "tra_du_thua": lambda: self._thu("CASH", 1.25),
            "ck": lambda: self._thu("TRANSFER"),
            "ck_thieu": lambda: self._thu("TRANSFER", 0.6),
            "tra_vi": lambda: self._thu("VI"),
            "tra_vi_thieu": lambda: self._thu("VI", 0.4),
            "giam_gia": lambda: self._thu("CASH", discount_value=70_000, **giam),
            "giam_gia_thieu": lambda: self._thu(
                "CASH", 0.5, discount_value=33_000, **giam
            ),
            "xac_minh": self._xac_minh_ck,
            "huy_cho": lambda: _huy_cho(p, ca, self._v()),
            "huy_phieu": lambda: _huy_phieu(p, ca, self._v()),
            "lam_xong": lambda: _lam_xong(p, ca, self._o()),
            "lam_xong_2": lambda: _lam_xong(p, ca, self._o()),
            "hoan_tac_xong": lambda: _hoan_tac_xong(p, ca, self._o()),
            "xong_lai": self._xong_lai,
            "khong_lam": lambda: _bo(p, ca, self._o()),
            "hoan_vi": self._hoan_vi,
            "xac_nhan_hoan": self._xac_nhan_hoan,
            "xoa_no": lambda: xoa_no(
                p, self.ql, visit_id=self._v(), ly_do="Gọi ba lần không nghe"
            ),
            "khoi_phuc_no": self._khoi_phuc,
            "ve": lambda: _ve(p, ca, self._v()),
            "luot_moi": self._luot_moi,
        }

    async def quay_doi(self) -> int:
        """Quầy đang đòi bao nhiêu cho các dịch vụ ĐÃ LÀM XONG."""
        xong = {
            str(r["id"])
            for r in await self.p.fetch(
                "SELECT o.id FROM service_order o JOIN visit v USING (visit_id)"
                " WHERE v.clinic_patient_id = $1::uuid"
                " AND o.execution_status = 'COMPLETED'",
                self.pid,
            )
        }
        # MỌI lượt của khách: việc chưa xong được mang sang lượt mới.
        luot = [
            str(r["visit_id"])
            for r in await self.p.fetch(
                "SELECT visit_id FROM visit WHERE clinic_patient_id = $1::uuid",
                self.pid,
            )
        ]
        async with self.p.acquire() as conn:
            hd = await hoa_don_con_no_lo(conn, clinic_id=CLINIC, visit_ids=luot)
        return sum(
            int(d.thanh_tien or 0)
            for h in hd.values()
            for d in h.dong
            if d.source_id in xong
        )


async def _so_lieu(p: asyncpg.Pool, pid: str, tu: Any, den: Any) -> tuple[Any, ...]:
    kw = {"clinic_id": CLINIC, "clinic_patient_id": pid}
    async with p.acquire() as conn:
        return (
            await thuc_thu_rong(conn, tu=tu, den=den, **kw),
            await doanh_thu_thuan(conn, tu=tu, den=den, **kw),
            await so_du(conn, luc=den, **kw),
        )


async def _kiem(k: Khach, tu: Any, den: Any) -> list[str]:
    """So sổ với số tính thẳng từ phiếu / dịch vụ. Rỗng = đúng."""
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


def _hat() -> list[int]:
    a, _, b = os.environ.get("MO_PHONG_HAT", "0-7").partition("-")
    return list(range(int(a), int(b or a) + 1))


@pytest.mark.parametrize("hat", _hat())
async def test_bam_bua_ba_so_luon_can(pool: asyncpg.Pool, hat: int) -> None:  # noqa: F811
    rnd = random.Random(7000 + hat)
    k = Khach(pool, rnd)
    await k.mo()
    dau = await _gio(pool)
    chup: list[tuple[Any, tuple[Any, ...]]] = []
    thu = 0
    while len(k.nhat_ky) < SO_BUOC and thu < SO_BUOC * 8:
        thu += 1
        ten = rnd.choice(sorted(k.nut()))
        try:
            await k.nut()[ten]()
        except (ClinicAIBaseException, AssertionError):
            continue  # nút không bấm được lúc này: máy từ chối, sổ không đổi
        k.nhat_ky.append(ten)
        await chay_ben_nhan(pool, *BEN_NHAN)
        den = await _gio(pool)
        loi = await _kiem(k, dau, den)
        assert not loi, f"hạt {hat}: {' → '.join(k.nhat_ky)} ⇒ {'; '.join(loi)}"
        chup.append((den, await _so_lieu(pool, k.pid, dau, den)))
    assert len(k.nhat_ky) >= SO_BUOC // 2, f"hạt {hat}: bấm được quá ít {k.nhat_ky}"
    print("NHAT_KY", " ".join(k.nhat_ky))  # -rP: đếm nút nào đã được bấm
    for den, cu in chup:
        assert await _so_lieu(pool, k.pid, dau, den) == cu, f"hạt {hat}: ngày cũ đổi số"
