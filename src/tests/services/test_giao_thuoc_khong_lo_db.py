"""Giao thuốc KHÔNG cần lô (28/09/2026) — đã BỎ 30/11; còn lại: gán lô cho NỢ CŨ.

28/09 Tuyền cho "bán luôn, lô nhập và gán sau": thiếu lô vẫn giao, dòng vào sổ
`thuoc_giao_chua_gan_lo`. 30/11 Tuyền chốt bỏ: chỉ bán thuốc có lô thật — kho chưa
có lô thì không thu, nút Giao không chọn lô thiếu hàng thì từ chối, không ghi sổ
chờ mới. Prod còn nợ cũ cần gán: các bài gán lô dựng nợ bằng `tao_no_cu` (đúng hai
thứ đường cũ từng ghi) — gán lô sau → ghi DISPENSE, tồn lô giảm, gán đúng một lần.
"""

# ruff: noqa: F811 — fixture `q` được IMPORT từ CP1.

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from clinicai.api.exceptions import ConflictError, ValidationError
from clinicai.services import ban_thuoc_service as bt
from clinicai.services.pharmacy_service import PharmacyService
from tests.no_cu_gan_lo import tao_no_cu
from tests.services.test_tien_thuoc_cp1_db import Quay, _hd, _nhap_lo, q  # noqa: F401
from tests.services.test_tien_thuoc_cp3_db import (
    _chon,
    _dong_da_xac_dinh,
    _huy_phieu,
    _thu,
    _ton,
)

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]


@pytest.fixture(autouse=True)
def _khong_tu_giao_khi_thu(monkeypatch: pytest.MonkeyPatch) -> None:
    # Bài kiểm nút Giao (còn sống cho lượt cũ / dòng bị bỏ qua) → tắt tự giao.
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "0")


@pytest.fixture(autouse=True)
def _tat_kho_thuoc(monkeypatch: pytest.MonkeyPatch) -> None:
    # Chế độ đang chạy trên prod: thu tiền thuốc không chờ kho.
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0")


async def _dong(q: Quay, rx: str) -> dict[str, Any]:
    man = await bt.man_nha_thuoc(q.pool, identity=q.duoc_si)
    luot = next(g for g in man["luot"] if g["visit_id"] == q.visit_id)
    return next(d for d in luot["dong"] if d["id"] == rx)


async def _giao_khong_lo(q: Quay, rx: str, so: Any) -> dict[str, Any]:
    return await PharmacyService(q.pool).cap_phat(
        identity=q.duoc_si, prescription_id=rx, drug_batch_id=None, so_luong=so
    )


async def _cho(q: Quay) -> list[dict[str, Any]]:
    kq = await PharmacyService(q.pool).cho_gan_lo(identity=q.duoc_si)
    return list(kq["dong"])


async def _thu_roi_het(q: Quay, drug: str) -> dict[str, Any]:
    """Thu khi kệ CÒN hàng (luật 30/11), rồi lô tạm quá hạn — dựng đúng tình trạng
    nợ cũ: đã thu, kệ không còn lô nào dùng được."""
    tam = await _nhap_lo(q, drug, 100)
    lan = await _thu(q)
    await q.pool.execute(
        "UPDATE drug_batch SET expiry_date = $2 WHERE id = $1::uuid",
        tam,
        date(2000, 1, 1),
    )
    return lan


async def _no(q: Quay, rx: str, so: Any) -> None:
    await tao_no_cu(q.pool, prescription_id=rx, so=so, staff_id=q.duoc_si.staff_id)


async def test_kho_chua_co_lo_khong_thu_khong_giao_khong_ghi_no(q: Quay) -> None:
    rx, drug = await _dong_da_xac_dinh(q, 10)
    assert [d.source_id for d in (await _hd(q, "thuoc")).dong_khoa] == [rx]
    with pytest.raises(ValidationError, match="không có khoản nào"):
        await _thu(q)
    await _thu_roi_het(q, drug)
    assert (await _dong(q, rx))["thao_tac"]["giao_khong_lo"] is True
    with pytest.raises(ConflictError, match="Hết ở quầy và kho"):
        await _giao_khong_lo(q, rx, 4)
    assert (await _dong(q, rx))["dispensed_qty"] == 0
    assert not [d for d in await _cho(q) if d["prescription_id"] == rx]


async def test_hoan_tac_lan_thu_dong_chua_gan_lo_ve_chua_giao(q: Quay) -> None:
    """Hoàn tác lần thu: dòng chờ gán lô (nợ cũ) huỷ có vết, dòng đơn về chưa giao
    nên ghi "Khách không lấy" được đúng sự thật."""
    rx, drug = await _dong_da_xac_dinh(q, 3)
    lan = await _thu_roi_het(q, drug)
    await _no(q, rx, 3)
    await _huy_phieu(q, lan["payment_cycle_id"])
    d = await _dong(q, rx)
    assert d["dispensed_qty"] == 0 and d["thao_tac"]["tu_choi"] is True
    huy = await q.pool.fetchrow(
        "SELECT huy_luc, huy_boi, huy_ly_do, drug_batch_id"
        " FROM thuoc_giao_chua_gan_lo WHERE prescription_id = $1::uuid",
        rx,
    )
    assert huy["huy_luc"] is not None and huy["huy_boi"] is not None
    assert huy["drug_batch_id"] is None and "Hoàn tác lần thu" in huy["huy_ly_do"]
    assert (await PharmacyService(q.pool).cho_gan_lo(identity=q.duoc_si))[
        "so_dong"
    ] >= 0
    await PharmacyService(q.pool).tu_choi(
        identity=q.duoc_si, prescription_id=rx, ly_do="Khách đổi ý"
    )


async def test_khong_giao_qua_so_ke(q: Quay) -> None:
    rx, drug = await _dong_da_xac_dinh(q, 5)
    await _nhap_lo(q, drug, 30)
    await _thu(q)
    with pytest.raises(ValidationError):
        await _giao_khong_lo(q, rx, 6)


async def test_gan_lo_sau_thi_kho_moi_tru_va_chi_gan_mot_lan(q: Quay) -> None:
    rx, drug = await _dong_da_xac_dinh(q, 8)
    await _thu_roi_het(q, drug)
    await _no(q, rx, 8)
    lo = await _nhap_lo(q, drug, 30)
    assert await _ton(q, lo) == 30, "nợ cũ chưa trừ kho"
    dong = next(d for d in await _cho(q) if d["prescription_id"] == rx)
    assert lo in {b["drug_batch_id"] for b in dong["lo_gan_duoc"]}
    svc = PharmacyService(q.pool)
    await svc.gan_lo_da_giao(identity=q.duoc_si, dong_id=dong["id"], drug_batch_id=lo)
    assert await _ton(q, lo) == 22
    assert dong["id"] not in {d["id"] for d in await _cho(q)}
    with pytest.raises(ConflictError):
        await svc.gan_lo_da_giao(
            identity=q.duoc_si, dong_id=dong["id"], drug_batch_id=lo
        )


async def test_da_chon_lo_nhung_lan_thu_khong_gan_lo_van_giao_khong_lo(
    q: Quay,
) -> None:
    # Thu không chờ kho: lô đã chọn KHÔNG gắn vào lần thu → trước bản này dòng
    # không có nút giao nào. Nay giao không lô được.
    rx, drug = await _dong_da_xac_dinh(q, 6)
    lo = await _nhap_lo(q, drug, 50)
    await _chon(q, rx, lo, 6)
    await _thu(q)
    assert (await _dong(q, rx))["thao_tac"]["giao_khong_lo"] is True
    await _giao_khong_lo(q, rx, 6)


async def test_quet_lo_o_dong_giao_khong_lo_giao_thang_tu_lo_do_va_kho_tru_ngay(
    q: Quay,
) -> None:
    """Bấm thật 14/10: quét tem lô rồi "Giao thuốc" ở dòng đã thu chưa phân lô —
    trước đây màn bỏ qua lô vừa quét (giao không lô, kho chưa trừ, không có dòng
    "Đã giao … Lô … Khách trả"). Nay giao kèm lô: kho trừ ngay, dòng xuất mang lô."""
    rx, drug = await _dong_da_xac_dinh(q, 8)
    lo = await _nhap_lo(q, drug, 30)
    await _thu(q)
    assert (await _dong(q, rx))["thao_tac"]["giao_khong_lo"] is True
    await PharmacyService(q.pool).cap_phat(
        identity=q.duoc_si, prescription_id=rx, drug_batch_id=lo, so_luong=3
    )
    assert await _ton(q, lo) == 27, "giao từ lô đã quét thì kho trừ ngay"
    xuat = (await _dong(q, rx))["xuat"]
    assert [float(x["so_luong"]) for x in xuat] == [3.0]
    assert xuat[0]["batch_code"], "dòng xuất mang mã lô — đủ để khách trả theo lô"
    # Không vào sổ "giao chưa gán lô" — lô đã rõ.
    assert not [d for d in await _cho(q) if d["prescription_id"] == rx]


async def test_dong_da_ban_theo_lo_thi_phai_giao_dung_lo(
    q: Quay, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Thu CHỜ kho (công tắc bật): lần thu gắn lô → giao đúng lô, không giao trơn.
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "1")
    rx, drug = await _dong_da_xac_dinh(q, 6)
    lo = await _nhap_lo(q, drug, 50)
    await _chon(q, rx, lo, 6)
    await _thu(q)
    assert (await _dong(q, rx))["thao_tac"]["giao_khong_lo"] is False
    with pytest.raises(ValidationError):
        await _giao_khong_lo(q, rx, 6)


async def _kha_dung(q: Quay, lo: str) -> tuple[float, float]:
    rows = await PharmacyService(q.pool).ton_kho(identity=q.duoc_si)
    r = next(r for r in rows if r["id"] == lo)
    return float(r["ton_kha_dung_thuoc"]), float(r["da_giao_chua_doi_chieu"])


async def test_giao_tru_kha_dung_gan_lo_kho_sau_khong_tru_hai_lan(q: Quay) -> None:
    rx, drug = await _dong_da_xac_dinh(q, 8)
    lo = await _nhap_lo(q, drug, 30)
    async with q.pool.acquire() as conn:
        await conn.execute(
            "UPDATE drug_batch SET noi_chua = 'KHO' WHERE id = $1::uuid", lo
        )
    await _thu_roi_het(q, drug)
    assert await _kha_dung(q, lo) == (30, 0)
    await _no(q, rx, 8)
    assert await _ton(q, lo) == 30  # chưa bịa lô
    assert await _kha_dung(q, lo) == (22, 8)
    dong = next(d for d in await _cho(q) if d["prescription_id"] == rx)
    assert (
        next(b for b in dong["lo_gan_duoc"] if b["drug_batch_id"] == lo)["noi_chua"]
        == "KHO"
    )
    svc = PharmacyService(q.pool)
    await svc.gan_lo_da_giao(identity=q.duoc_si, dong_id=dong["id"], drug_batch_id=lo)
    assert await _ton(q, lo) == 22
    assert await _kha_dung(q, lo) == (22, 0)
    with pytest.raises(ConflictError):
        await svc.gan_lo_da_giao(
            identity=q.duoc_si, dong_id=dong["id"], drug_batch_id=lo
        )
    assert await _kha_dung(q, lo) == (22, 0)


async def test_gan_lo_dong_thoi_chi_ghi_mot_lan(q: Quay) -> None:
    import asyncio

    rx, drug = await _dong_da_xac_dinh(q, 8)
    await _thu_roi_het(q, drug)
    await _no(q, rx, 8)  # nợ cũ chờ gán lô
    lo = await _nhap_lo(q, drug, 30)
    dong = next(d for d in await _cho(q) if d["prescription_id"] == rx)
    svc = PharmacyService(q.pool)
    results = await asyncio.gather(
        *(
            svc.gan_lo_da_giao(identity=q.duoc_si, dong_id=dong["id"], drug_batch_id=lo)
            for _ in range(2)
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(r, ConflictError) for r in results) == 1
    assert await _ton(q, lo) == 22
    assert await _kha_dung(q, lo) == (22, 0)


async def test_pending_thuoc_khac_khong_mo_gac_xuat_kho(q: Quay) -> None:
    import asyncpg

    rx, drug = await _dong_da_xac_dinh(q, 8)
    await _thu_roi_het(q, drug)
    await _no(q, rx, 8)
    from tests.services.test_tien_thuoc_cp1_db import _thuoc

    khac = await _thuoc(q, ten=f"Thuốc khác {q.duoi}")
    lo = await _nhap_lo(q, khac, 30)
    async with q.pool.acquire() as conn:
        await conn.execute("UPDATE drug_batch SET noi_chua='KHO' WHERE id=$1::uuid", lo)
        with pytest.raises(asyncpg.ExclusionViolationError):
            await conn.execute(
                "INSERT INTO inventory_txn"
                " (clinic_id, drug_batch_id, txn_type, quantity, ref_type, ref_id)"
                " VALUES ($1::uuid,$2::uuid,'DISPENSE',-8,'prescription',$3::uuid)",
                q.duoc_si.clinic_id,
                lo,
                rx,
            )
    assert await _ton(q, lo) == 30


async def test_kha_dung_khong_cong_lan_don_vi_va_cho_phep_lo_thieu_nhap(
    q: Quay,
) -> None:
    rx, drug = await _dong_da_xac_dinh(q, 8)
    vien = await _nhap_lo(q, drug, 3)
    hop = await _nhap_lo(q, drug, 20, don_vi="hộp")
    # Chỉ 3 viên đổi được; lô hộp (chưa hệ số) KHÔNG bị cộng vào → dòng khoá (30/11).
    (d,) = (await _hd(q, "thuoc")).dong_khoa
    assert d.source_id == rx and (d.ly_do_khoa or "").startswith("Chỉ còn 3 viên")
    with pytest.raises(ValidationError, match="không có khoản nào"):
        await _thu(q)
    assert await _kha_dung(q, vien) == (3, 0)
    assert await _kha_dung(q, hop) == (20, 0)


async def test_doi_chieu_khong_dung_hang_khach_tra_cho_kiem(q: Quay) -> None:
    from tests.services.test_tien_thuoc_cp5_db import _tra, _xuat

    rx, drug = await _dong_da_xac_dinh(q, 10)
    await _thu_roi_het(q, drug)
    await _no(q, rx, 8)  # nợ cũ chờ gán lô
    lo = await _nhap_lo(q, drug, 8)
    svc = PharmacyService(q.pool)
    dong = next(d for d in await _cho(q) if d["prescription_id"] == rx)
    await svc.gan_lo_da_giao(identity=q.duoc_si, dong_id=dong["id"], drug_batch_id=lo)
    await _tra(q, await _xuat(q, rx), 8)
    assert await _ton(q, lo) == 8
    assert await _kha_dung(q, lo) == (0, 0)
    # Hàng trả chờ kiểm không bán lại: giao tiếp 2 bị từ chối, không ghi nợ mới.
    with pytest.raises(ConflictError, match="Hết ở quầy và kho"):
        await _giao_khong_lo(q, rx, 2)
    await _no(q, rx, 2)  # nợ cũ khác của cùng dòng
    dong = next(d for d in await _cho(q) if d["prescription_id"] == rx)
    assert not dong["lo_gan_duoc"], "hàng trả chờ kiểm không được gợi ý"
    with pytest.raises(ValidationError):
        await svc.gan_lo_da_giao(
            identity=q.duoc_si, dong_id=dong["id"], drug_batch_id=lo
        )
    assert await _ton(q, lo) == 8
    assert await _kha_dung(q, lo) == (-2, 2)


async def test_khach_tra_lo_kho_hoan_tien_va_cach_ly(q: Quay) -> None:
    from tests.services.test_tien_thuoc_cp5_db import _xuat

    rx, drug = await _dong_da_xac_dinh(q, 8)
    lo = await _nhap_lo(q, drug, 30)
    async with q.pool.acquire() as conn:
        await conn.execute("UPDATE drug_batch SET noi_chua='KHO' WHERE id=$1::uuid", lo)
    await _thu_roi_het(q, drug)
    await _no(q, rx, 8)
    svc = PharmacyService(q.pool)
    dong = next(d for d in await _cho(q) if d["prescription_id"] == rx)
    await svc.gan_lo_da_giao(identity=q.duoc_si, dong_id=dong["id"], drug_batch_id=lo)
    kq = await svc.khach_tra_thuoc(
        identity=q.duoc_si,
        dispense_txn_id=await _xuat(q, rx),
        so_luong=3,
        ly_do="Khách trả ba viên",
        ket_cuc_tien="HOAN",
        hinh_thuc="CASH",
    )
    assert kq["hoan"]["refund_id"]
    assert await _ton(q, lo) == 25
    assert await _kha_dung(q, lo) == (22, 0), "hàng trả chờ kiểm không bán lại"
    async with q.pool.acquire() as conn:
        r = await conn.fetchrow(
            "SELECT disposition, returned_qty, refund_id::text FROM drug_return"
            " WHERE id=$1::uuid",
            kq["drug_return_id"],
        )
        assert r["disposition"] is None
        assert float(r["returned_qty"]) == 3
        assert r["refund_id"] == kq["hoan"]["refund_id"]
        tien = await conn.fetchrow(
            "SELECT amount, status FROM payment_refund WHERE refund_id=$1::uuid",
            r["refund_id"],
        )
        assert float(tien["amount"]) == 15000
        assert tien["status"] == "COMPLETED"


async def test_nhan_tra_vao_kho_khong_co_ho_so_tra_bi_chan(q: Quay) -> None:
    import asyncpg

    rx, drug = await _dong_da_xac_dinh(q, 8)
    lo = await _nhap_lo(q, drug, 30)
    async with q.pool.acquire() as conn:
        await conn.execute("UPDATE drug_batch SET noi_chua='KHO' WHERE id=$1::uuid", lo)
        with pytest.raises(asyncpg.ExclusionViolationError):
            await conn.execute(
                "INSERT INTO inventory_txn"
                " (clinic_id, drug_batch_id, txn_type, quantity, ref_type, ref_id)"
                " VALUES ($1::uuid,$2::uuid,'RETURN_RECEIVED',3,"
                " 'drug_return',$3::uuid)",
                q.duoc_si.clinic_id,
                lo,
                rx,
            )
    assert await _ton(q, lo) == 30
