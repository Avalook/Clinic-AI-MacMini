"""Cửa quyền của Huỷ đơn chờ thu + In đơn chưa thu (Tuyền 03/12/2026).

Thu ngân thuốc (lego "Thu tiền thuốc") cũng huỷ / mở lại CẢ đơn chờ thu được — dùng
lại đúng đường "Khách không mua đơn này" của nhà thuốc, không viết đường thứ hai.
Các lệnh chạm lô (mở lại từng dòng, giao, chọn lô) vẫn chỉ nhà thuốc.
"""

from __future__ import annotations

from clinicai.main import app

THU_HOAC_NHA_THUOC = {"pharmacy.dispense", "payment.medicine.collect"}


def _quyen(path: str, method: str) -> set[str]:
    for route in app.routes:
        if getattr(route, "path", "") == path and method in getattr(
            route, "methods", set()
        ):
            return {
                q
                for d in route.dependant.dependencies  # type: ignore[attr-defined]
                for q in getattr(d.call, "quyen", ())
            }
    raise AssertionError(f"không thấy đường {method} {path}")


def test_huy_va_mo_lai_ca_don_thu_ngan_thuoc_bam_duoc() -> None:
    for p in ("/api/v1/pharmacy/khong-lay-ca-don", "/api/v1/pharmacy/mo-lai-ca-don"):
        assert _quyen(p, "POST") == THU_HOAC_NHA_THUOC, p


def test_mo_lai_tung_dong_va_tu_choi_tung_dong_van_chi_nha_thuoc() -> None:
    assert _quyen("/api/v1/pharmacy/mo-lai-dong", "POST") == {"pharmacy.dispense"}
    assert _quyen("/api/v1/pharmacy/refuse", "POST") == {"pharmacy.dispense"}


def test_in_don_chua_thu_hoi_quyen_thu_thuoc_hoac_nha_thuoc() -> None:
    assert (
        _quyen("/api/v1/cashier/don-chua-thu/{visit_id}", "GET") == THU_HOAC_NHA_THUOC
    )
