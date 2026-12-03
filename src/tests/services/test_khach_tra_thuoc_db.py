"""Khách trả thuốc ở Kho → Nhập thuốc (Tuyền duyệt 03/12/2026,
docs/KE-HOACH-KHACH-TRA-THUOC.md mục 6 — ca biên).

Bất biến ép ở Postgres: trả không vượt số đã giao (`drug_return_guard` đếm bằng
`so_da_tra`, bỏ phiếu đã hoàn tác); mỗi phiếu hoàn tác một lần
(`uq_phieu_kho_hoan_tac_cua`); sổ tiền `tien_hoan_thuoc` chỉ thêm.
"""

# ruff: noqa: F811 — fixture q / co được import từ CP1 / G7.

from __future__ import annotations

import asyncio
import uuid
from decimal import Decimal
from typing import Any

import pytest

from clinicai.api.exceptions import ConflictError, ValidationError
from clinicai.services.khach_tra_thuoc import doc, ghi, hoan_tac, kiem
from clinicai.services.pharmacy_service import PharmacyService
from tests.services.test_kho_quay_db import (
    Co,
    _bat,
    _chuyen,
    _don,
    _id_dich,
    _nhap_kho,
    _ton_noi,
    co,  # noqa: F401
)
from tests.services.test_tien_thuoc_cp1_db import Quay, q  # noqa: F401
from tests.services.test_tien_thuoc_cp3_db import _kd, _thu, _ton

pytest_plugins = ["tests.services.test_luot_kham_service_db"]
pytestmark = [pytest.mark.db, pytest.mark.asyncio]

D = Decimal


@pytest.fixture(autouse=True)
def _giao_tay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLINICAI_TU_GIAO_KHI_THU", "0")
    monkeypatch.setenv("CLINICAI_DRUG_PAYMENT_REQUIRES_INVENTORY", "0")


async def _da_giao(co: Co, giao: int = 10, *, tach: bool = False) -> dict[str, Any]:
    """Một dòng đơn `giao` viên đã thu tiền và đã giao từ một lô QUẦY."""
    rx, drug = await _don(co, giao)
    if tach:
        await _bat(co)
        lo = _id_dich(await _chuyen(co, await _nhap_kho(co, drug, 30), 20))
    else:
        lo = await _nhap_kho(co, drug, 20)
    await _thu(co.q)
    await PharmacyService(co.q.pool).cap_phat(
        identity=co.ds, prescription_id=rx, drug_batch_id=lo, so_luong=giao
    )
    r = await co.q.pool.fetchrow(
        "SELECT t.id::text AS txn, p.clinic_patient_id::text AS khach"
        " FROM inventory_txn t JOIN prescription p ON p.id = t.ref_id"
        " WHERE t.ref_id = $1::uuid AND t.txn_type = 'DISPENSE'",
        rx,
    )
    don_gia = await co.q.pool.fetchval(
        "SELECT unit_price FROM payment_bill_line WHERE source_id = $1", rx
    )
    return {
        "rx": rx,
        "drug": drug,
        "lo": lo,
        "txn": r["txn"],
        "khach": r["khach"],
        "gia": int(don_gia),
    }


async def _tra(
    co: Co, g: dict[str, Any], so: Any, noi: str | None = None, khoa: str = ""
) -> dict[str, Any]:
    return await ghi.ghi_phieu_hoan(
        co.q.pool,
        identity=co.ds,
        khoa_gui=khoa or uuid.uuid4().hex,
        clinic_patient_id=g["khach"],
        noi_ve=noi,
        dong=[{"dispense_txn_id": g["txn"], "so_luong": so}],
    )


async def _hoan_tac(co: Co, phieu: str) -> dict[str, Any]:
    return await hoan_tac.hoan_tac_phieu_hoan(
        co.q.pool,
        identity=co.ds,
        khoa_gui=uuid.uuid4().hex,
        phieu_id=phieu,
        ly_do="Ghi nhầm khách",
    )


async def _tien(co: Co, g: dict[str, Any]) -> int:
    return int(
        await co.q.pool.fetchval(
            "SELECT coalesce(sum(t.so_tien), 0) FROM tien_hoan_thuoc t"
            " JOIN drug_return r ON r.id = t.drug_return_id"
            " WHERE r.original_dispense_txn_id = $1::uuid",
            g["txn"],
        )
    )


async def _da_tra(co: Co, g: dict[str, Any]) -> Decimal:
    return D(
        str(
            await co.q.pool.fetchval(
                "SELECT public.so_da_tra(clinic_id, id) FROM inventory_txn"
                " WHERE id = $1::uuid",
                g["txn"],
            )
        )
    )


# ── Ca 1 + 6: trả đúng số → về đúng lô, bán được ngay, tiền ghi sổ riêng ──────


async def test_tra_ve_dung_lo_ban_duoc_ngay_va_ghi_tien(co: Co) -> None:
    g = await _da_giao(co, 10)
    ton, kd = await _ton(co.q, g["lo"]), await _kd(co.q, g["lo"])
    kq = await _tra(co, g, "4")
    assert kq["ma_phieu"].startswith("HT-") and kq["tong_tien"] == 4 * g["gia"]
    # Thử ngược ca 6: bỏ UPDATE disposition='BAN_LAI' ở ghi._ghi_dong → khả dụng
    # không tăng (lần trả chờ quyết bị `drug_batch_kha_dung` trừ ra).
    assert await _ton(co.q, g["lo"]) == ton + 4
    assert await _kd(co.q, g["lo"]) == kd + 4
    r = await co.q.pool.fetchrow(
        "SELECT disposition, reason, phieu_kho_id::text FROM drug_return"
        " WHERE original_dispense_txn_id = $1::uuid",
        g["txn"],
    )
    assert r["disposition"] == "BAN_LAI" and r["phieu_kho_id"] == kq["id"]
    assert r["reason"].startswith("Khách ") and "thuộc lô" in r["reason"]
    assert await _tien(co, g) == 4 * g["gia"]
    # Không đụng quỹ: không có khoản hoàn tiền nào.
    assert not await co.q.pool.fetchval(
        "SELECT count(*) FROM payment_refund WHERE visit_id = $1::uuid", co.q.visit_id
    )


async def test_tra_qua_so_da_giao_bi_409_va_xem_truoc_bao_do(co: Co) -> None:
    g = await _da_giao(co, 10)
    xem = await kiem.xem_truoc_tra(
        co.q.pool,
        identity=co.ds,
        clinic_patient_id=g["khach"],
        noi_ve=None,
        dong=[{"dispense_txn_id": g["txn"], "so_luong": 11}],
    )
    assert xem["co_loi"] is True and "vượt" in xem["dong"][0]["loi"]
    # Thử ngược ca 1: bỏ dòng `elif luong > con` ở kiem.cac_dong → trigger DB vẫn
    # chặn, nhưng không còn là ConflictError câu tiếng Việt.
    with pytest.raises(ConflictError, match="vượt"):
        await _tra(co, g, 11)
    await _tra(co, g, 6)
    with pytest.raises(ConflictError, match="còn trả được \\(4\\)"):
        await _tra(co, g, 5)
    await _tra(co, g, 4)
    assert await _da_tra(co, g) == 10


async def test_hai_nguoi_cung_tra_mot_dong_chi_mot_nguoi_thang(co: Co) -> None:
    g = await _da_giao(co, 10)
    kq = await asyncio.gather(_tra(co, g, 7), _tra(co, g, 7), return_exceptions=True)
    loi = [k for k in kq if isinstance(k, BaseException)]
    assert len(loi) == 1 and isinstance(loi[0], ConflictError)
    assert await _da_tra(co, g) == 7


@pytest.mark.parametrize("rac", ["abc", "-1", 0, "", None, True, "1e999"])
async def test_so_rac_la_loi_nguoi_doc_duoc(co: Co, rac: Any) -> None:
    g = await _da_giao(co, 2)
    with pytest.raises(ValidationError, match="Nhập số lượng trả"):
        await _tra(co, g, rac)


async def test_gui_lai_cung_khoa_khong_ghi_hai_lan(co: Co) -> None:
    g = await _da_giao(co, 10)
    a = await _tra(co, g, 3, khoa="khoa-tra-1")
    b = await _tra(co, g, 3, khoa="khoa-tra-1")
    assert b["id"] == a["id"] and b["gui_lai"] is True
    assert await _da_tra(co, g) == 3


async def test_lan_giao_cua_khach_khac_khong_tra_duoc(co: Co) -> None:
    g = await _da_giao(co, 3)
    khac = await co.q.pool.fetchval(
        "SELECT clinic_patient_id::text FROM patient"
        " WHERE clinic_patient_id <> $1::uuid LIMIT 1",
        g["khach"],
    )
    with pytest.raises(Exception, match="không phải thuốc đã giao"):
        await _tra(co, {**g, "khach": khac}, 1)


# ── Ca 2: lần giao đã hoàn tác ────────────────────────────────────────────


async def test_lan_giao_da_hoan_tac_khong_hien_khong_tra(co: Co) -> None:
    g = await _da_giao(co, 3)
    await PharmacyService(co.q.pool).hoan_tac_giao(
        identity=co.ds, dispense_txn_id=g["txn"], ly_do="Giao nhầm"
    )
    don = await doc.thuoc_da_giao(
        co.q.pool, identity=co.ds, clinic_patient_id=g["khach"]
    )
    tat_ca = {d["dispense_txn_id"] for p in don["phieu"] for d in p["dong"]}
    assert g["txn"] not in tat_ca
    with pytest.raises(ConflictError, match="hoàn tác"):
        await _tra(co, g, 1)


# ── Ca 2b: gom theo phiếu thu (Tuyền 03/12: khách → phiếu → bấm bung dòng) ──


async def test_dong_da_giao_nam_duoi_phieu_thu_da_thu(co: Co) -> None:
    g = await _da_giao(co, 4)
    don = await doc.thuoc_da_giao(
        co.q.pool, identity=co.ds, clinic_patient_id=g["khach"]
    )
    cycle = await co.q.pool.fetchval(
        "SELECT payment_cycle_id::text FROM payment_bill_line WHERE source_id = $1",
        g["rx"],
    )
    (p,) = [
        p for p in don["phieu"] if g["txn"] in {d["dispense_txn_id"] for d in p["dong"]}
    ]
    assert p["id"] == cycle and p["ma"].startswith("PT-") and p["con_tra_duoc"]
    await _tra(co, g, 4)
    don = await doc.thuoc_da_giao(
        co.q.pool, identity=co.ds, clinic_patient_id=g["khach"]
    )
    (p,) = [p for p in don["phieu"] if p["id"] == cycle]
    assert not p["con_tra_duoc"] and p["dong"][0]["da_tra_het"]


async def test_phieu_hoan_cua_khach_chi_phieu_goc_co_co_hoan_tac(co: Co) -> None:
    """Danh sách bệnh nhân: một dòng mỗi phiếu gốc; hoàn tác → cờ, không thêm dòng."""
    g = await _da_giao(co, 6)
    a = await _tra(co, g, 2)
    b = await _tra(co, g, 1)
    await _hoan_tac(co, a["id"])
    ds = await doc.phieu_hoan_cua_khach(
        co.q.pool, identity=co.ds, clinic_patient_id=g["khach"]
    )
    assert [(p["id"], p["da_hoan_tac"]) for p in ds] == [
        (b["id"], False),
        (a["id"], True),
    ]
    khac = str(uuid.uuid4())
    assert (
        await doc.phieu_hoan_cua_khach(
            co.q.pool, identity=co.ds, clinic_patient_id=khac
        )
        == []
    )


async def test_gom_theo_phieu_moi_nhat_truoc_khong_phieu_cuoi() -> None:
    from datetime import datetime, timezone

    t = [datetime(2026, 11, d, tzinfo=timezone.utc) for d in (1, 2, 3)]

    def r(pid: str | None, luc: datetime) -> dict[str, Any]:
        return {"phieu_thu_id": pid, "luc_thu": luc, "tong_phieu": 1000}

    def d(i: int, het: bool = False) -> dict[str, Any]:
        return {"dispense_txn_id": str(i), "giao_luc": t[0], "da_tra_het": het}

    kq = doc.gom_theo_phieu(
        [
            (r(None, t[2]), d(1)),
            (r("aaaa1111-0000", t[0]), d(2, het=True)),
            (r("bbbb2222-0000", t[1]), d(3)),
            (r("aaaa1111-0000", t[0]), d(4, het=True)),
        ]
    )
    assert [p["ma"] for p in kq] == ["PT-BBBB2222", "PT-AAAA1111", "Không có phiếu thu"]
    assert [len(p["dong"]) for p in kq] == [1, 2, 1]
    assert [p["con_tra_duoc"] for p in kq] == [True, False, True]


# ── Ca 3: tách kho / quầy — chọn nơi nhập về ──────────────────────────────


async def test_tach_kho_bat_buoc_chon_noi_ve(co: Co) -> None:
    g = await _da_giao(co, 5, tach=True)
    with pytest.raises(ValidationError, match="Quầy hay Kho"):
        await _tra(co, g, 1)


async def test_ve_quay_tang_lo_quay(co: Co) -> None:
    g = await _da_giao(co, 5, tach=True)
    truoc = await _ton_noi(co, g["drug"])
    await _tra(co, g, 2, noi="QUAY")
    assert await _ton_noi(co, g["drug"]) == {
        "KHO": truoc["KHO"],
        "QUAY": truoc["QUAY"] + 2,
    }


async def test_ve_kho_tang_kho_quay_giu_nguyen_co_phieu_chuyen(co: Co) -> None:
    g = await _da_giao(co, 5, tach=True)
    truoc = await _ton_noi(co, g["drug"])
    kq = await _tra(co, g, 3, noi="KHO")
    # Thử ngược ca 3: bỏ lời gọi `_chuyen_theo` ở ghi._ghi_trong → QUAY +3, KHO +0.
    assert await _ton_noi(co, g["drug"]) == {
        "KHO": truoc["KHO"] + 3,
        "QUAY": truoc["QUAY"],
    }
    ck = await co.q.pool.fetchrow(
        "SELECT huong, ly_do FROM phieu_kho WHERE loai = 'CHUYEN' AND ly_do = $1",
        f"Khách trả thuốc — phiếu {kq['ma_phieu']}",
    )
    assert ck is not None and ck["huong"] == "QUAY_KHO"
    ly = await co.q.pool.fetchval(
        "SELECT reason FROM drug_return WHERE phieu_kho_id = $1::uuid", kq["id"]
    )
    assert "tại kho" in ly


# ── Ca 7: hoàn tác ─────────────────────────────────────────────────────────


async def test_hoan_tac_tra_kho_va_tien_ve_nhu_cu_va_tra_lai_duoc(co: Co) -> None:
    g = await _da_giao(co, 10)
    ton, kd = await _ton(co.q, g["lo"]), await _kd(co.q, g["lo"])
    kq = await _tra(co, g, 4)
    await _hoan_tac(co, kq["id"])
    assert (await _ton(co.q, g["lo"]), await _kd(co.q, g["lo"])) == (ton, kd)
    assert await _tien(co, g) == 0
    assert await _da_tra(co, g) == 0
    with pytest.raises(ConflictError, match="đã hoàn tác"):
        await _hoan_tac(co, kq["id"])
    await _tra(co, g, 10)  # ghi nhầm thì trả lại đủ được
    assert await _da_tra(co, g) == 10


async def test_hoan_tac_khi_da_ban_mat_bi_409(co: Co) -> None:
    g = await _da_giao(co, 10)
    kq = await _tra(co, g, 4)
    con = D(str(await _kd(co.q, g["lo"])))
    async with co.q.pool.acquire() as conn:
        await PharmacyService._ghi_so_trong(
            conn,
            identity=co.ds,
            drug_batch_id=g["lo"],
            txn_type="ADJUST",
            quantity=-(con - 1),
            reason="Bán hết (thử)",
            ref_type="manual",
            ref_id=None,
        )
    with pytest.raises(ConflictError, match="đã bán bớt"):
        await _hoan_tac(co, kq["id"])


async def test_hoan_tac_phieu_ve_kho_chuyen_nguoc(co: Co) -> None:
    g = await _da_giao(co, 5, tach=True)
    truoc = await _ton_noi(co, g["drug"])
    kq = await _tra(co, g, 3, noi="KHO")
    await _hoan_tac(co, kq["id"])
    assert await _ton_noi(co, g["drug"]) == truoc


# ── Đọc: danh sách phiếu, phiếu in, cờ lượt khám ──────────────────────────


async def test_phieu_in_theo_luot_va_co_luot(co: Co) -> None:
    g = await _da_giao(co, 10)
    kq = await _tra(co, g, 2)
    ds = await doc.danh_sach_phieu_hoan(co.q.pool, identity=co.ds)
    assert kq["id"] in {p["id"] for p in ds}
    ins = await doc.phieu_hoan_de_in(co.q.pool, identity=co.ds, visit_id=co.q.visit_id)
    assert [p["id"] for p in ins] == [kq["id"]]
    assert ins[0]["dong"][0]["so_luong"] == 2
    # Cờ màn Khách hàng (`man_khach_hang_service` gọi thẳng hàm SQL này).
    co_phieu = "SELECT public.co_phieu_hoan($1::uuid, $2::uuid)"
    assert await co.q.pool.fetchval(co_phieu, co.ds.clinic_id, co.q.visit_id)
    await _hoan_tac(co, kq["id"])
    assert not await co.q.pool.fetchval(co_phieu, co.ds.clinic_id, co.q.visit_id)
