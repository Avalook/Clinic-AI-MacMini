"""Kế hoạch lưu đơn theo mức dấu vết — hàm thuần (CP6 bước 4b, 20/09/2026)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from clinicai.services import ban_thuoc_service as bt
from clinicai.services.dinh_chinh_don import lap_ke_hoach


def _i(rx: str | None, ten: str, sl: str, lieu: str | None = None) -> dict[str, Any]:
    return {"id": rx, "drug_name": ten, "quantity": sl, "dosage": lieu}


def _cu(rx: str, muc: int, ten: str = "A", sl: str = "10 viên") -> dict[str, Any]:
    return {
        "id": rx,
        "drug_name_raw": ten,
        "quantity": sl,
        "dosage_instructions": "S1",
        "caution": None,
        "muc": muc,
    }


@pytest.mark.parametrize(
    ("muc", "gui", "viec"),
    [
        (0, _i("r", "A", "10 viên", "T2"), "sua_huong_dan"),
        (0, _i("r", "B", "10 viên", "S1"), "sua_thuoc"),
        (1, _i("r", "A", "10 viên", "T2"), "sua_huong_dan"),
        (1, _i("r", "A", "5 viên", "S1"), "thay"),
        (2, _i("r", "A", "10 viên", "T2"), "thay"),
        (2, _i("r", "a ", " 10  VIÊN", "S1"), None),  # khác hoa/khoảng trắng
    ],
)
def test_ke_hoach_theo_muc(muc: int, gui: dict[str, Any], viec: str | None) -> None:
    kh = lap_ke_hoach([_cu("r", muc)], [gui])
    lam = [k for k in ("sua_huong_dan", "sua_thuoc", "thay") if getattr(kh, k)]
    assert lam == ([viec] if viec else [])
    assert kh.can_dinh_chinh == (viec == "thay")


@pytest.mark.parametrize(("muc", "viec"), [(0, "xoa"), (1, "bo"), (2, "bo")])
def test_ke_hoach_bo_dong(muc: int, viec: str) -> None:
    kh = lap_ke_hoach([_cu("r", muc)], [])
    assert getattr(kh, viec) and kh.can_dinh_chinh == (viec == "bo")


def test_bo_dong_tao_trong_dinh_chinh_thi_go_khong_xoa() -> None:
    # Trigger `prescription_dinh_chinh_guard` cấm DELETE dòng có
    # created_in_correction_id dù mức dấu vết = 0. Xoá thẳng = CheckViolation → 500
    # (local 09/12: bấm mẫu đơn thay cả đơn). Phải gỡ (cần lý do đính chính).
    cu = {**_cu("r", 0), "tu_dinh_chinh": True}
    kh = lap_ke_hoach([cu], [])
    assert not kh.xoa and kh.bo == [cu] and kh.can_dinh_chinh


@pytest.mark.parametrize(
    ("them", "doi"),
    [
        ({}, False),
        ({"cach_dung_ct": None}, False),
        (
            {"cach_dung_ct": {"kieu": "ngay", "moi_lan": "1", "so_lan": 2}},
            False,
        ),
        ({"cach_dung_ct": {"kieu": "chu"}}, True),
    ],
)
def test_doi_cach_dung_giu_nguyen_chu(them: dict[str, Any], doi: bool) -> None:
    cu = {
        **_cu("r", 0),
        "cach_dung_ct": '{"kieu":"ngay","moi_lan":"1.0","so_lan":2}',
    }
    moi = {**_i("r", "A", "10 viên", "S1"), **them}

    kh = lap_ke_hoach([cu], [moi])

    assert kh.sua_huong_dan == ([(cu, moi)] if doi else [])


def test_thao_tac_dong_lich_su_chi_con_huy_chua_giao() -> None:
    chung: dict[str, Any] = {
        "gd": bt.SAN_SANG,
        "dong_da_chot": False,
        "da_giao": Decimal(0),
        "co_thuoc_kho": True,
        "co_don_vi": True,
        "co_so_ke": True,
        "can_lo": Decimal(10),
        "da_chon": Decimal(0),
        "co_phan_lo": False,
        "so_ban": Decimal(10),
    }
    assert any(bt.thao_tac_dong(**chung).values())
    assert not any(bt.thao_tac_dong(**chung, lich_su=True).values())
    ls = bt.thao_tac_dong(
        **{**chung, "gd": bt.DA_THU},
        chua_giao=Decimal(3),
        lich_su=True,
    )
    assert [k for k, v in ls.items() if v] == ["huy_chua_giao"]
