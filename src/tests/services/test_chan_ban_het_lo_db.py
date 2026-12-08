"""Chỉ bán thuốc có lô thật ở quầy / kho — HOÁ ĐƠN và GIAO (Tuyền chốt 30/11/2026,
`docs/KE-HOACH-CHAN-BAN-THUOC-HET-LO.md`).

    scripts/test-nhanh.sh src/tests/services/test_chan_ban_het_lo_db.py

1. Lượt 3 thuốc, 1 hết: tiền chỉ 2 dòng; thu xong trừ đúng 2 lô; dòng 3 không giao,
   không vào sổ chờ gán lô; hoá đơn KHÔNG khoá cả lượt.
2. Quầy 2 + kho 3, mua 4: dòng khoá, câu nói kho còn 3 — chuyển kho → quầy rồi
   mới thu, chỉ trừ ở quầy (Tuyền 08/12, bỏ luật 16/11). Gác DB: xem
   `test_tu_giao_khi_thu_db.test_h_…`.
3. Kê 4 còn 2: dòng khoá, lý do "Chỉ còn 2 …" — máy không tự hạ số (cách A).
4. Chuyển khoản chờ xác minh giữ hàng: lượt khác thấy số đã trừ.
5. Thu rồi hoàn tác: lô về số cũ.
6. Hai lần thu giành lô cuối: một bên PAID và giao đủ; bên kia bị từ chối — không
   ai PAID mà không giao. Ép thứ tự bằng khoá DB, không đoán giờ.
9. Dòng đã PAID rồi kho về 0: hoá đơn cũ không đổi, không bị đánh khoá.
"""

# ruff: noqa: F811 — fixture `q`, `co` được IMPORT.

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest

from clinicai.api.exceptions import BillChangedError, ConflictError, ValidationError
from clinicai.core.clock import hom_nay_vn
from clinicai.services.pharmacy_service import PharmacyService
from clinicai.services.thuoc.het_hang import HET
from tests.services.test_kho_quay_db import (  # noqa: F401
    Co,
    _bat,
    _chuyen,
    _id_dich,
    _nhap_kho,
    co,
)
from tests.services.test_tien_thuoc_cp1_db import (  # noqa: F401
    Quay,
    _don,
    _hd,
    _nhap_lo,
    _thuoc,
    q,
    tao_quay,
)
from tests.services.test_tien_thuoc_cp3_db import _huy_phieu, _thu, _xac_minh

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _mac_dinh_prod(monkeypatch: pytest.MonkeyPatch) -> None:
    # Prod: thu không giữ chỗ lô, thu xong giao luôn.
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0")
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "1")


async def _dong(q: Quay, thuoc: str, so: int) -> str:
    rx = await _don(q, so)
    await PharmacyService(q.pool).xac_dinh_thuoc(
        identity=q.duoc_si, prescription_id=rx, drug_catalog_id=thuoc
    )
    return rx


async def _ton(q: Quay, *lo: str) -> list[Decimal]:
    return [
        Decimal(
            str(
                await q.pool.fetchval(
                    "SELECT quantity_on_hand FROM drug_batch WHERE id = $1::uuid", x
                )
            )
        )
        for x in lo
    ]


async def _da_giao(q: Quay, rx: str) -> Decimal:
    return Decimal(
        str(
            await q.pool.fetchval(
                "SELECT dispensed_qty FROM prescription WHERE id = $1::uuid", rx
            )
        )
    )


async def _cho_gan(q: Quay) -> int:
    return int(
        await q.pool.fetchval(
            "SELECT count(*) FROM thuoc_giao_chua_gan_lo g JOIN prescription p"
            " ON p.id = g.prescription_id WHERE p.visit_id = $1::uuid",
            q.visit_id,
        )
    )


async def test_1_ba_thuoc_mot_het_chi_thu_hai_dong(q: Quay) -> None:
    a, b = await _thuoc(q, 5_000, f"A {q.duoi}"), await _thuoc(q, 7_000, f"B {q.duoi}")
    c = await _thuoc(q, 9_000, f"C {q.duoi}")
    lo_a, lo_b = await _nhap_lo(q, a, 10), await _nhap_lo(q, b, 10)
    rx_a, rx_b, rx_c = await _dong(q, a, 2), await _dong(q, b, 3), await _dong(q, c, 1)

    hd = await _hd(q, "thuoc")
    assert hd.tong == 2 * 5_000 + 3 * 7_000
    assert hd.van_de == [] and hd.thu_duoc  # không khoá cả hoá đơn
    assert [(d.source_id, d.ly_do_khoa) for d in hd.dong_khoa] == [(rx_c, HET)]
    api = {d["source_id"]: d for d in hd.cho_api()["dong"]}
    assert api[rx_c]["khoa"] is True and api[rx_c]["thanh_tien"] is None
    assert api[rx_c]["sua_so_mo_khoa"] is False  # hết hẳn: hạ số không mở
    assert api[rx_a]["khoa"] is False and api[rx_a]["ly_do_khoa"] is None

    kq = await _thu(q)
    assert kq["status"] == "PAID"
    assert await _ton(q, lo_a, lo_b) == [8, 7]
    assert [await _da_giao(q, x) for x in (rx_a, rx_b, rx_c)] == [2, 3, 0]
    assert await _cho_gan(q) == 0
    chup = await q.pool.fetch(
        "SELECT source_id FROM payment_bill_line WHERE payment_cycle_id = $1::uuid",
        kq["payment_cycle_id"],
    )
    assert {r["source_id"] for r in chup} == {rx_a, rx_b}  # dòng khoá không chụp

    # 5. Hoàn tác: lô về đúng số cũ.
    await _huy_phieu(q, kq["payment_cycle_id"])
    assert await _ton(q, lo_a, lo_b) == [10, 10]
    assert [await _da_giao(q, x) for x in (rx_a, rx_b)] == [0, 0]


async def test_2_quay_hai_kho_ba_mua_bon_phai_chuyen_truoc(co: Co) -> None:
    """Tuyền 08/12: quầy chỉ bán lô ĐANG Ở QUẦY. Kho còn thì dòng khoá, câu nói
    kho còn bao nhiêu; chuyển kho → quầy xong mới thu được, và chỉ trừ ở quầy."""
    await _bat(co)
    thuoc = await _thuoc(co.q)
    kho = await _nhap_kho(co, thuoc, 5, han=hom_nay_vn() + timedelta(days=300))
    quay = _id_dich(await _chuyen(co, kho, 2))
    rx = await _dong(co.q, thuoc, 4)
    (d,) = (await _hd(co.q, "thuoc")).dong_khoa
    assert d.source_id == rx and d.ly_do_khoa == (
        "Chỉ còn 2 viên — sửa số lượng còn 2 viên để thu"
        " (kho còn 3 viên: chuyển kho → quầy để bán đủ)"
    )
    with pytest.raises(ValidationError, match="không có khoản nào"):
        await _thu(co.q)
    assert await _ton(co.q, quay, kho) == [2, 3]  # không trừ gì ở kho

    # Người kho chuyển thêm 2 ra quầy (cùng lô → cùng dòng quầy) → thu được.
    assert _id_dich(await _chuyen(co, kho, 2)) == quay
    assert (await _hd(co.q, "thuoc")).dong_khoa == []
    kq = await _thu(co.q)
    assert kq["status"] == "PAID"
    assert await _ton(co.q, quay, kho) == [0, 1]
    assert await _da_giao(co.q, rx) == 4
    noi = await co.q.pool.fetch(
        "SELECT b.noi_chua, x.reason FROM inventory_txn x"
        " JOIN drug_batch b ON b.id = x.drug_batch_id"
        " WHERE x.ref_id = $1::uuid AND x.txn_type = 'DISPENSE'",
        rx,
    )
    assert {(r["noi_chua"], r["reason"]) for r in noi} == {("QUAY", None)}


async def test_3_ke_bon_con_hai_khoa_dong_noi_ro(q: Quay) -> None:
    thuoc = await _thuoc(q)
    lo = await _nhap_lo(q, thuoc, 2)
    rx = await _dong(q, thuoc, 4)
    hd = await _hd(q, "thuoc")
    (d,) = hd.dong_khoa
    assert d.source_id == rx and d.ly_do_khoa is not None
    assert d.ly_do_khoa.startswith("Chỉ còn 2 viên")
    assert hd.cho_api()["dong"][0]["sua_so_mo_khoa"] is True  # quầy mở ô số
    assert hd.tong == 0 and hd.dong == []
    with pytest.raises(ValidationError, match="không có khoản nào"):
        await _thu(q)
    # Quầy sửa còn 2 → mở khoá, thu được, trừ đúng 2.
    await q.pool.execute(
        "UPDATE prescription SET purchased_qty = 2 WHERE id = $1::uuid", rx
    )
    hd2 = await _hd(q, "thuoc")
    assert hd2.dong_khoa == [] and hd2.tong == 2 * 5_000
    assert hd2.revision != hd.revision
    await _thu(q)
    assert await _ton(q, lo) == [0]


async def test_4_chuyen_khoan_cho_giu_hang_luot_khac_thay_da_tru(q: Quay) -> None:
    thuoc = await _thuoc(q)
    lo = await _nhap_lo(q, thuoc, 5)
    await _dong(q, thuoc, 4)
    cho = await _thu(q, "TRANSFER")
    assert cho["status"] == "PENDING_VERIFICATION"
    assert await _ton(q, lo) == [5]  # chưa trừ — nhưng đã hứa 4

    q2 = await tao_quay(q.pool)
    rx2 = await _dong(q2, thuoc, 2)
    (d,) = (await _hd(q2, "thuoc")).dong_khoa
    assert d.source_id == rx2 and (d.ly_do_khoa or "").startswith("Chỉ còn 1 viên")
    # Lần chờ của chính lượt 1 không bị đánh khoá: xác minh không HOA_DON_DOI.
    assert (await _hd(q, "thuoc")).dong_khoa == []
    xm = await _xac_minh(q, cho["payment_cycle_id"])
    assert not xm.get("can_doi_soat")
    assert await _ton(q, lo) == [1]


async def test_9_da_thu_roi_kho_ve_0_hoa_don_khong_doi(q: Quay) -> None:
    thuoc = await _thuoc(q)
    lo = await _nhap_lo(q, thuoc, 3)
    rx = await _dong(q, thuoc, 3)
    truoc = await _hd(q, "thuoc")
    await _thu(q)
    assert await _ton(q, lo) == [0]
    sau = await _hd(q, "thuoc")
    assert sau.dong_khoa == [] and sau.revision == truoc.revision
    assert [d.source_id for d in sau.dong] == [rx]


async def test_giao_tay_khi_het_hang_bi_tu_choi_khong_ghi_no(
    q: Quay, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lưới an toàn thứ hai: nút Giao (không chọn lô) không còn ghi sổ chờ gán lô."""
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "0")
    thuoc = await _thuoc(q)
    lo = await _nhap_lo(q, thuoc, 3)
    rx = await _dong(q, thuoc, 3)
    await _thu(q)
    await q.pool.execute(  # sau lúc thu, lô hết hạn → không còn gì giao được
        "UPDATE drug_batch SET expiry_date = $2 WHERE id = $1::uuid",
        lo,
        hom_nay_vn() - timedelta(days=1),
    )
    with pytest.raises(ConflictError, match="Hết ở quầy và kho"):
        await PharmacyService(q.pool).cap_phat(
            identity=q.duoc_si, prescription_id=rx, drug_batch_id=None, so_luong=3
        )
    assert await _cho_gan(q) == 0 and await _ton(q, lo) == [3]
    assert await _da_giao(q, rx) == 0


async def test_6_hai_quay_gianh_lo_cuoi_khong_ai_tra_tien_khong_hang(q: Quay) -> None:
    thuoc = await _thuoc(q, ten=f"Lô cuối {uuid.uuid4().hex[:6]}")
    lo = await _nhap_lo(q, thuoc, 5)
    q2 = await tao_quay(q.pool)
    rx1, rx2 = await _dong(q, thuoc, 5), await _dong(q2, thuoc, 5)
    async with q.pool.acquire() as khac:
        tx = khac.transaction()
        await tx.start()
        await khac.execute(
            "SELECT 1 FROM drug_batch WHERE id = $1::uuid FOR UPDATE", lo
        )
        # Cả hai lần thu đều đã thấy hoá đơn "còn 5" (dấu tính trước) rồi bấm Thu.
        t1 = asyncio.create_task(_thu(q))
        t2 = asyncio.create_task(_thu(q2))
        for _ in range(500):  # chờ ĐIỀU KIỆN DB: cả hai xếp hàng sau khoá lô
            if (
                await q.pool.fetchval(
                    "SELECT count(*) FROM pg_stat_activity WHERE"
                    " wait_event_type = 'Lock' AND query ILIKE '%drug_batch%'"
                )
                >= 2
            ):
                break
            await asyncio.sleep(0.02)
        else:
            pytest.fail("hai lần thu không xếp hàng sau khoá lô")
        await tx.commit()
    kq = await asyncio.gather(t1, t2, return_exceptions=True)
    thang = [k for k in kq if isinstance(k, dict)]
    thua = [k for k in kq if not isinstance(k, dict)]
    assert len(thang) == 1 and thang[0]["status"] == "PAID"
    assert len(thua) == 1 and isinstance(thua[0], BillChangedError | ValidationError)
    assert await _ton(q, lo) == [0]
    assert sorted([await _da_giao(q, rx1), await _da_giao(q2, rx2)]) == [0, 5]
    # Bất biến: mọi dòng thuốc nằm trong lần thu PAID đều đã giao đủ.
    assert not await q.pool.fetchval(
        "SELECT EXISTS (SELECT 1 FROM payment_bill_line bl JOIN payment_cycle c"
        "  ON c.payment_cycle_id = bl.payment_cycle_id"
        "  JOIN prescription p ON p.id::text = bl.source_id"
        " WHERE c.status = 'PAID' AND bl.kind = 'thuoc'"
        "   AND p.id = ANY($1::uuid[]) AND p.dispensed_qty < bl.quantity)",
        [rx1, rx2],
    )
