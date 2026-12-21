"""Tiền của màn Lịch sử thu (``quay_thu_tong``) và module gom tổng
(``tai_chinh/doc/tong_dong_tien``) — hàm thuần, kế hoạch tài chính chặng 1b-A/B."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from clinicai.services.quay_thu_service import gom_theo_khach
from clinicai.services.quay_thu_tong import ap_tien_lich_su, thuc_thu_cua_phieu
from clinicai.services.tai_chinh.doc.dong_tien import LoaiTien, SuViecTien
from clinicai.services.tai_chinh.doc.tong_dong_tien import (
    OTien,
    gom,
    gom_theo,
    khung_ngay,
    ngay_cua_viec_tien,
)

C1 = "11111111-0000-4000-8000-000000000001"
C2 = "22222222-0000-4000-8000-000000000002"
C3 = "44444444-0000-4000-8000-000000000004"
R1 = "33333333-0000-4000-8000-000000000003"
#: 01/12/2026 10:00 giờ VN.
D1 = datetime(2026, 12, 1, 3, 0, tzinfo=timezone.utc)
GIO = timedelta(hours=1)


def _sv(
    loai: LoaiTien,
    so: int,
    ht: str = "CASH",
    *,
    cid: str = C1,
    vid: str = "v1",
    rid: str | None = None,
    luc: datetime = D1,
    kind: str = "dich_vu",
) -> SuViecTien:
    return SuViecTien(loai, luc, so, ht, None, cid, rid, vid, kind, None)


def _lan(cid: str, vid: str, amount: int, **kw: Any) -> dict[str, Any]:
    return {
        "id": cid,
        "visit_id": vid,
        "status": "PAID",
        "amount": amount,
        "method": "CASH",
        "paid_at": D1.isoformat(),
        **kw,
    }


def _hoan(rid: str, vid: str, amount: int, status: str = "COMPLETED") -> dict[str, Any]:
    return {
        "refund_id": rid,
        "visit_id": vid,
        "amount": amount,
        "status": status,
        "method": "CASH",
        "created_at": (D1 + GIO).isoformat(),
    }


# ---------------------------------------------------------------------------
# Lịch sử thu ở quầy
# ---------------------------------------------------------------------------


def test_bon_o_tong_ca_thuong_khong_doi_so() -> None:
    """Mẫu cũ của ``test_tong_lich_su``: thu 600k CK (QR cũ) hoàn 300k; thu 200k
    TM huỷ cùng ngày — số giữ như trước khi đổi luật."""
    khach = gom_theo_khach(
        [
            _lan(C1, "v1", 600_000, method="QR"),
            _lan(C2, "v2", 200_000, status="VOIDED", closed_at=(D1 + GIO).isoformat()),
        ],
        [_hoan(R1, "v1", 300_000)],
        {},
        {},
    )
    ds = [
        _sv("THU", 600_000, "TRANSFER"),
        _sv("HOAN", -300_000, rid=R1, luc=D1 + GIO),
        _sv("THU", 200_000, cid=C2, vid="v2"),
        _sv("HUY", -200_000, cid=C2, vid="v2", luc=D1 + GIO),
    ]
    assert ap_tien_lich_su(khach, ds, "dich_vu") == {
        "tong_thu": 800_000,
        "tien_mat": 200_000,
        "chuyen_khoan": 600_000,
        "hoan": 500_000,
    }
    dong = {g["visit_id"]: (g["tong_goc"], g["tong_hoan"], g["con_lai"]) for g in khach}
    assert dong == {"v1": (600_000, 300_000, 300_000), "v2": (200_000, 200_000, 0)}


def test_hoan_mot_phan_roi_huy_khong_tru_hai_lan() -> None:
    """Kế hoạch 3.3: thu 1tr, hoàn 300k, rồi huỷ. Cách cũ: Hoàn/huỷ 1,3tr, còn lại
    −300k. Dòng tiền: hoàn −300k, huỷ chỉ trừ 700k chưa hoàn → ra đúng 1tr."""
    khach = gom_theo_khach(
        [
            _lan(
                C1,
                "v1",
                1_000_000,
                status="VOIDED",
                closed_at=(D1 + 2 * GIO).isoformat(),
            )
        ],
        [_hoan(R1, "v1", 300_000)],
        {},
        {},
    )
    ds = [
        _sv("THU", 1_000_000),
        _sv("HOAN", -300_000, rid=R1, luc=D1 + GIO),
        _sv("HUY", -700_000, luc=D1 + 2 * GIO),
    ]
    tong = ap_tien_lich_su(khach, ds, "dich_vu")
    assert tong["hoan"] == 1_000_000
    (g,) = khach
    assert (g["tong_goc"], g["tong_hoan"], g["con_lai"]) == (1_000_000, 1_000_000, 0)
    huy = next(e for e in g["su_kien"] if e["loai"] == "huy")
    assert huy["so_tien"] == -700_000, "dòng huỷ hiện đúng phần chưa hoàn"


KHUNG_D1 = [(D1 - 10 * GIO, D1 + 14 * GIO)]


def test_hoan_du_roi_huy_dong_huy_hien_0() -> None:
    """Phiếu thuốc hoàn ĐỦ rồi mới huỷ (dịch vụ bị chặn huỷ khi đã có hoàn):
    huỷ không còn tiền nào rời két → dòng huỷ trong khung hiện 0, không −cả phiếu."""
    khach = gom_theo_khach(
        [
            _lan(
                C1,
                "v1",
                1_000_000,
                status="VOIDED",
                closed_at=(D1 + 2 * GIO).isoformat(),
            )
        ],
        [_hoan(R1, "v1", 1_000_000)],
        {},
        {},
    )
    ds = [_sv("THU", 1_000_000), _sv("HOAN", -1_000_000, rid=R1, luc=D1 + GIO)]
    tong = ap_tien_lich_su(khach, ds, "dich_vu", KHUNG_D1)
    assert tong["hoan"] == 1_000_000
    (g,) = khach
    assert g["con_lai"] == 0
    huy = next(e for e in g["su_kien"] if e["loai"] == "huy")
    assert huy["so_tien"] == 0


def test_hoan_chi_xong_sau_khung_khong_vao_o() -> None:
    """Hoàn lập trong khung (dòng hiện) nhưng chi xong sau khung: chưa phải tiền
    ra của khung này — ô Hoàn/huỷ không trừ."""
    khach = gom_theo_khach(
        [_lan(C1, "v1", 500_000)], [_hoan(R1, "v1", 200_000)], {}, {}
    )
    tong = ap_tien_lich_su(khach, [_sv("THU", 500_000)], "dich_vu", KHUNG_D1)
    assert (tong["hoan"], khach[0]["con_lai"]) == (0, 500_000)


def test_doi_hinh_thuc_trong_khung_chuyen_o_giu_tong() -> None:
    khach = gom_theo_khach([_lan(C1, "v1", 500_000)], [], {}, {})
    ds = [
        _sv("THU", 500_000),
        _sv("DOI_HINH_THUC", -500_000, luc=D1 + GIO),
        _sv("DOI_HINH_THUC", 500_000, "TRANSFER", luc=D1 + GIO),
    ]
    assert ap_tien_lich_su(khach, ds, "dich_vu") == {
        "tong_thu": 500_000,
        "tien_mat": 0,
        "chuyen_khoan": 500_000,
        "hoan": 0,
    }
    assert khach[0]["con_lai"] == 500_000


def test_chi_cong_phieu_dang_hien_va_dung_loai_tien() -> None:
    """Tổng = cộng các dòng đang thấy: phiếu đã bị lọc (C3) và tiền thuốc không vào."""
    khach = gom_theo_khach([_lan(C1, "v1", 100_000)], [], {}, {})
    ds = [
        _sv("THU", 100_000),
        _sv("THU", 900_000, cid=C3, vid="v9"),
        _sv("THU", 50_000, kind="thuoc"),
    ]
    assert ap_tien_lich_su(khach, ds, "dich_vu")["tong_thu"] == 100_000


def test_hoan_cho_va_huy_ngoai_khung_khong_vao_o() -> None:
    """Hoàn còn chờ không phải tiền ra. Phiếu huỷ ngày khác: dòng huỷ vẫn hiện
    (lịch sử, số cả phiếu) nhưng ô hôm nay không trừ."""
    khach = gom_theo_khach(
        [
            _lan(
                C1,
                "v1",
                200_000,
                status="VOIDED",
                closed_at="2026-12-03T03:00:00+00:00",
            )
        ],
        [_hoan(R1, "v1", 50_000, status="PENDING")],
        {},
        {},
    )
    tong = ap_tien_lich_su(khach, [_sv("THU", 200_000)], "dich_vu")
    assert tong["hoan"] == 0 and tong["tong_thu"] == 200_000
    (g,) = khach
    assert g["con_lai"] == 200_000
    huy = next(e for e in g["su_kien"] if e["loai"] == "huy")
    assert huy["so_tien"] == -200_000


def test_khong_co_gi() -> None:
    assert ap_tien_lich_su([], [], "dich_vu") == {
        "tong_thu": 0,
        "tien_mat": 0,
        "chuyen_khoan": 0,
        "hoan": 0,
    }


# ---------------------------------------------------------------------------
# Module gom tổng
# ---------------------------------------------------------------------------


def test_gom_va_gom_theo() -> None:
    ds = [
        _sv("THU", 1000),
        _sv("HUY", -400),
        _sv("HOAN", -100, "TRANSFER", rid=R1),
        _sv("DOI_HINH_THUC", -200),
        _sv("DOI_HINH_THUC", 200, "TRANSFER"),
    ]
    t = gom(ds)
    assert t == OTien(thu=1000, huy=-400, hoan=-100, doi=0)
    assert (t.thuc_thu, t.ra) == (500, 500)
    theo = gom_theo(ds, lambda s: s.hinh_thuc)
    assert theo["CASH"] == OTien(thu=1000, huy=-400, doi=-200)
    assert theo["TRANSFER"].thuc_thu == 100
    assert gom([]) == OTien()


def test_ngay_vn_theo_gio_viet_nam() -> None:
    # 17:30 UTC ngày 1 = 00:30 ngày 2 giờ VN.
    s = _sv("THU", 1, luc=datetime(2026, 12, 1, 17, 30, tzinfo=timezone.utc))
    assert ngay_cua_viec_tien(s) == date(2026, 12, 2)


def test_khung_ngay_khong_ca_la_ca_ngay_vn() -> None:
    ((tu, den),) = khung_ngay(date(2026, 12, 1), date(2026, 12, 2))
    assert tu == datetime(2026, 11, 30, 17, tzinfo=timezone.utc)
    assert den == datetime(2026, 12, 2, 17, tzinfo=timezone.utc)


def test_khung_ngay_cat_ca_theo_ngay_va_bo_khung_rong() -> None:
    utc = timezone.utc
    ngay = date(2026, 12, 1)  # 30/11 17:00 → 01/12 17:00 UTC
    starts = [
        datetime(2026, 11, 30, 15, tzinfo=utc),  # tràn sang hôm trước → cắt
        datetime(2026, 12, 1, 9, tzinfo=utc),
        datetime(2026, 12, 2, 1, tzinfo=utc),  # hôm sau → bỏ
    ]
    ends = [
        datetime(2026, 11, 30, 20, tzinfo=utc),
        datetime(2026, 12, 1, 12, tzinfo=utc),
        datetime(2026, 12, 2, 5, tzinfo=utc),
    ]
    assert khung_ngay(ngay, ngay, starts, ends) == [
        (
            datetime(2026, 11, 30, 17, tzinfo=utc),
            datetime(2026, 11, 30, 20, tzinfo=utc),
        ),
        (datetime(2026, 12, 1, 9, tzinfo=utc), datetime(2026, 12, 1, 12, tzinfo=utc)),
    ]
    assert khung_ngay(ngay, ngay, [], []) == []


def test_thuc_thu_tab_giao_dich_tru_huy_va_hoan() -> None:
    """Ô tổng tab Giao dịch (1b-C, Tuyền đồng ý 21/12): thực thu = thu − huỷ −
    hoàn TRONG khung, chỉ phiếu đang hiện, đúng loại quầy; đổi hình thức giữ tổng."""
    ds = [
        _sv("THU", 1_000_000),
        _sv("HOAN", -300_000, rid=R1, luc=D1 + GIO),
        _sv("DOI_HINH_THUC", -200_000, luc=D1 + GIO),
        _sv("DOI_HINH_THUC", 200_000, "TRANSFER", luc=D1 + GIO),
        _sv("THU", 500_000, cid=C2, vid="v2"),
        _sv("HUY", -500_000, cid=C2, vid="v2", luc=D1 + GIO),
        _sv("THU", 700_000, cid=C3, vid="v3"),  # phiếu không hiện
        _sv("THU", 900_000, cid=C1, kind="thuoc"),  # quầy khác
    ]
    assert thuc_thu_cua_phieu(ds, {C1, C2}, ["dich_vu"]) == 700_000
    assert thuc_thu_cua_phieu(ds, {C1, C2, C3}, ["dich_vu", "thuoc"]) == 2_300_000
    assert thuc_thu_cua_phieu([], {C1}, ["dich_vu"]) == 0
