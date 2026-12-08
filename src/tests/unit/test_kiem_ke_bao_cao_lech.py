"""Báo cáo lấy LẦN KIỂM CUỐI, lệch ghi SO VỚI SỔ (Tuyền 08/12/2026).

Mỗi lần chốt đã đưa sổ về số đếm của nó, nên lệch ghi trên lần 2 là so với sổ đã
chỉnh theo lần 1. Ví dụ Tuyền duyệt: sổ 100, lần 1 đếm nhầm 90 (−10, sổ về 90),
lần 2 đếm lại 95 (+5 so với 90) → báo cáo: kiểm 95, lệch so với sổ −5 (không +5).
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from clinicai.services.kiem_ke.bao_cao import chon_dau_cuoi

NGAY = date(2026, 12, 8)


def _lan(
    pid: str,
    gio: int,
    dem: int,
    lech: int,
    *,
    chua_ap: int | None = None,
    hoan_tac: bool = False,
    ngay: date = NGAY,
) -> dict[str, object]:
    return {
        "location_id": "cs",
        "drug_catalog_id": "a",
        "don_vi": "hộp",
        "dem": Decimal(dem),
        "lech": Decimal(lech),
        "chua_ap": None if chua_ap is None else Decimal(chua_ap),
        "hoan_tac": hoan_tac,
        "phieu_id": pid,
        "ngay": ngay,
        "goc_luc": datetime(2026, 12, 8, gio, tzinfo=timezone.utc),
    }


def test_mot_lan_lech_nhu_ghi() -> None:
    k = chon_dau_cuoi([], [_lan("l1", 8, 90, -10)])
    assert k[("a", "hộp", "CUOI")]["dem"] == 90
    assert k[("a", "hộp", "CUOI")]["lech"] == -10


def test_kiem_lai_lech_so_voi_so_khong_so_voi_lan_truoc() -> None:
    k = chon_dau_cuoi([], [_lan("l1", 8, 90, -10), _lan("l2", 9, 95, 5)])
    cuoi = k[("a", "hộp", "CUOI")]
    assert (cuoi["dem"], cuoi["lech"], cuoi["phieu_id"]) == (95, -5, "l2")
    # Hai lần cùng ngày KHÔNG tự thành đầu ngày / cuối ngày.
    assert ("a", "hộp", "DAU") not in k


def test_phan_chua_ap_cua_lan_truoc_khong_tinh() -> None:
    # Lần 1 lệch −10 nhưng chỉ trừ được 8 (thuốc đã đi): sổ về 92, lần 2 đếm 95 → +3.
    k = chon_dau_cuoi([], [_lan("l1", 8, 90, -10, chua_ap=-2), _lan("l2", 9, 95, 3)])
    assert k[("a", "hộp", "CUOI")]["lech"] == -5


def test_lan_truoc_da_hoan_tac_khong_tinh() -> None:
    k = chon_dau_cuoi(
        [], [_lan("l1", 8, 90, -10, hoan_tac=True), _lan("l2", 9, 95, -5)]
    )
    assert k[("a", "hộp", "CUOI")]["lech"] == -5


def test_dau_ky_la_lan_cuoi_truoc_khoang() -> None:
    truoc = [_lan("h", 20, 100, 0, ngay=date(2026, 12, 7))]
    k = chon_dau_cuoi([], [_lan("l1", 8, 90, -10)], truoc)
    assert k[("a", "hộp", "DAU")]["phieu_id"] == "h"
