"""Điểm cuối cho quản lý tự sửa giờ ca — GET/PATCH `/api/v1/ca-lam-viec`.

Đây là đường GHI vào cấu hình đang chạy của phòng khám, nên ba thứ phải đúng và
mỗi thứ hỏng theo một kiểu riêng:

* **Lớp gác** — sai thì Lễ tân đổi được giờ ca của cả phòng khám.
* **Phạm vi phòng khám** — `clinic_id` phải suy từ membership. Nhận từ body thì
  phòng khám A sửa được phòng khám B, và đó là lỗi hệ thống nhiều phòng khám
  nặng nhất có thể có.
* **Ghi đè cả cụm** — vá từng ca sẽ để ca cũ nằm im trong cấu hình, người sửa
  tưởng đã bỏ ca tối mà hệ vẫn xếp ca tối.
"""

from __future__ import annotations

import inspect
import json
from contextlib import asynccontextmanager
from typing import Any

import pytest

from clinicai.api.exceptions import ValidationError
from clinicai.api.identity import ClinicRole, StaffIdentity
from clinicai.api.v1.routers import config as router_config
from clinicai.api.v1.routers.config import (
    CaLamViecRequest,
    GioMoCuaRequest,
    KhungCaRequest,
    doc_ca_lam_viec,
    sua_ca_lam_viec,
)


class TestLopGac:
    def test_ca_hai_diem_cuoi_deu_gac_bang_luat_dat_lich(self) -> None:
        """Sửa giờ ca: chỉ Quản lý; đọc: Trưởng ca + Quản lý (Tuyền chốt 15/09/2026
        — luật đặt lịch để quản lý đặt; trước đó Trưởng ca sửa được)."""
        assert "_BOOKING_POLICY_GUARD" in inspect.getsource(
            router_config.sua_ca_lam_viec
        )
        assert "_BOOKING_POLICY_READ" in inspect.getsource(
            router_config.doc_ca_lam_viec
        )

    def test_gac_khong_gom_le_tan_hay_cskh(self) -> None:
        nguon = inspect.getsource(router_config)
        dong = next(
            d for d in nguon.splitlines() if d.startswith("_BOOKING_POLICY_GUARD =")
        )
        # 21 lego (25/09/2026): sửa giờ ca = lego "Cài đặt phòng khám" — hỏi
        # QUYỀN, không mở theo vai nào (trưởng ca, lễ tân, CSKH không có lego này
        # trong gói mẫu).
        assert 'cua_quyen("config.clinic.manage")' in dong
        for cam in ("TRUONG_CA", "RECEPTION", "CSKH", "DOCTOR", "require_role"):
            assert cam not in dong, f"{cam} không được sửa giờ ca của phòng khám"


class TestPhamViPhongKham:
    def test_clinic_id_suy_tu_membership_khong_nhan_tu_body(self) -> None:
        """Nhận `clinic_id` từ body là phòng khám A sửa được phòng khám B."""
        nguon = inspect.getsource(router_config.sua_ca_lam_viec)
        assert "identity.clinic_id" in nguon
        assert "body.clinic_id" not in nguon

        than = inspect.getsource(router_config.CaLamViecRequest)
        assert "clinic_id" not in than, "thân request không được có clinic_id"

    def test_moi_cau_sql_deu_loc_theo_clinic_id(self) -> None:
        for ham in (router_config.doc_ca_lam_viec, router_config.sua_ca_lam_viec):
            nguon = inspect.getsource(ham)
            for tu in ("FROM clinic c", "UPDATE public.clinic"):
                if tu in nguon:
                    assert "$1::uuid" in nguon, ham.__name__


class TestGhiDeCaCum:
    def test_ghi_ca_cum_ca_lam_viec_chu_khong_va_tung_ca(self) -> None:
        """`jsonb_set` vào `{ca_lam_viec}`, không vào `{ca_lam_viec,SANG}`. Câu SQL
        ghi nằm ở ``gio_ca_theo_ngay.luu_gio_ca`` (1c) — router chỉ gọi nó."""
        from clinicai.services import gio_ca_theo_ngay

        assert "luu_gio_ca(" in inspect.getsource(router_config.sua_ca_lam_viec)
        nguon = inspect.getsource(gio_ca_theo_ngay.luu_gio_ca)
        assert "'{ca_lam_viec}'" in nguon
        for ma in ("{ca_lam_viec,SANG}", "{ca_lam_viec,CHIEU}", "{ca_lam_viec,TOI}"):
            assert ma not in nguon, "vá từng ca sẽ để ca cũ nằm im trong cấu hình"

    def test_co_kiem_cau_hinh_truoc_khi_ghi(self) -> None:
        nguon = inspect.getsource(router_config.sua_ca_lam_viec)
        vi_tri_kiem = nguon.find("kiem_cau_hinh_ca")
        vi_tri_ghi = nguon.find("UPDATE public.clinic")
        assert vi_tri_kiem != -1, "phải kiểm cấu hình"
        assert vi_tri_ghi != -1
        assert vi_tri_kiem < vi_tri_ghi, "phải kiểm TRƯỚC khi ghi"

    def test_khong_dung_toi_bang_lich_hen(self) -> None:
        """Thu ca lại KHÔNG được huỷ lịch cũ nằm ngoài ca.

        Phạt người dùng vì dữ liệu có trước luật là cách chắc nhất để họ không
        dám sửa cấu hình nữa.
        """
        nguon = inspect.getsource(router_config.sua_ca_lam_viec)
        for bang in ("appointment", "visit", "work_item"):
            assert bang not in nguon, f"đường sửa cấu hình không được chạm {bang}"


class TestDangDuLieu:
    def test_gio_phai_dung_dang_hh_mm(self) -> None:
        nguon = inspect.getsource(router_config.KhungCaRequest)
        assert "pattern" in nguon and r"\d{2}:\d{2}" in nguon

    def test_get_tra_kem_gio_mo_cua(self) -> None:
        """Màn hình phải cảnh báo "ca tràn ngoài giờ đóng cửa" ngay lúc gõ."""
        nguon = inspect.getsource(router_config.doc_ca_lam_viec)
        assert "gio_mo_cua" in nguon
        assert "'hours'" in nguon


# ── Chạy thật, không chỉ đọc mã ────────────────────────────────────────────
#
# Mấy bài trên soi NGUỒN nên chúng bắt được "quên gác quyền" nhưng không bắt
# được "câu SQL sai" hay "trả sai hình dạng". Phần dưới chạy chính hai hàm ấy
# với một pool giả.

CA_DANG_DUNG = {
    "SANG": {"bat_dau": "08:00", "ket_thuc": "13:00"},
    "CHIEU": {"bat_dau": "14:00", "ket_thuc": "17:30"},
    "TOI": {"bat_dau": "17:30", "ket_thuc": "21:30"},
}
GIO_ROWS = [{"thu": t, "mo": "07:00", "dong": "22:00"} for t in range(7)]


class _Conn:
    def __init__(self, settings: object) -> None:
        self._settings = settings
        self.da_ghi: list[tuple[str, tuple[Any, ...]]] = []

    async def fetchval(self, sql: str, *args: object) -> object:
        return self._settings

    async def fetch(self, sql: str, *args: object) -> list[Any]:
        return GIO_ROWS

    async def execute(self, sql: str, *args: object) -> None:
        self.da_ghi.append((sql, args))

    @asynccontextmanager
    async def transaction(self):  # type: ignore[no-untyped-def]
        yield


class _Pool:
    def __init__(self, conn: _Conn) -> None:
        self._conn = conn

    @asynccontextmanager
    async def acquire(self):  # type: ignore[no-untyped-def]
        yield self._conn


def _ai() -> StaffIdentity:
    return StaffIdentity(
        staff_id="s1",
        auth_user_id="u1",
        full_name="Quản lý",
        department="MANAGEMENT",
        role=ClinicRole.MANAGEMENT,
        clinic_id="a0000000-0000-4000-8000-000000000001",
        location_id="fe45d9f6-0d67-428d-9d16-5ba5c36befff",
        location_name="Kim Ngưu",
    )


def _ghi_settings_ca(conn: _Conn) -> list[tuple[Any, ...]]:
    """Các lần ghi giờ ca vào ``clinic.settings`` (không tính ``gio_ca_hieu_luc``)."""
    return [
        a
        for s, a in conn.da_ghi
        if "UPDATE public.clinic" in s and "'{ca_lam_viec}'" in s
    ]


def _yeu_cau(**doi: dict[str, str]) -> CaLamViecRequest:
    cum = {**CA_DANG_DUNG, **doi}
    return CaLamViecRequest(
        ca_lam_viec={m: KhungCaRequest(**k) for m, k in cum.items()}
    )


@pytest.mark.asyncio
async def test_doc_tra_du_ba_ca_kem_nhan_va_gio_mo_cua() -> None:
    conn = _Conn(json.dumps({"ca_lam_viec": CA_DANG_DUNG}))
    ra = await doc_ca_lam_viec(identity=_ai(), pool=_Pool(conn))

    ca = ra["ca_lam_viec"]
    assert isinstance(ca, dict)
    assert set(ca) == {"SANG", "CHIEU", "TOI"}
    assert ca["TOI"] == {"bat_dau": "17:30", "ket_thuc": "21:30", "nhan": "Tối"}
    # Giờ mở cửa đi kèm để màn hình cảnh báo tại chỗ, không đợi bấm Lưu.
    assert isinstance(ra["gio_mo_cua"], dict)
    assert ra["gio_mo_cua"]["1"] == {"mo": "07:00", "dong": "22:00"}


@pytest.mark.asyncio
async def test_doc_khi_chua_khai_thi_tra_ca_mac_dinh_chu_khong_rong() -> None:
    """Ba ô trống trông y hệt "chưa khai ca" và mời người dùng gõ đè lên."""
    ra = await doc_ca_lam_viec(identity=_ai(), pool=_Pool(_Conn(None)))
    ca = ra["ca_lam_viec"]
    assert isinstance(ca, dict)
    assert set(ca) == {"SANG", "CHIEU", "TOI"}


@pytest.mark.asyncio
async def test_sua_hop_le_thi_ghi_dung_mot_lan_va_dung_cum() -> None:
    conn = _Conn(json.dumps({"ca_lam_viec": CA_DANG_DUNG}))
    ra = await sua_ca_lam_viec(
        body=_yeu_cau(TOI={"bat_dau": "18:00", "ket_thuc": "21:00"}),
        identity=_ai(),
        pool=_Pool(conn),
    )
    assert ra["ok"] is True
    ghi_settings = _ghi_settings_ca(conn)
    assert len(ghi_settings) == 1, "chỉ ghi clinic.settings một lần"
    ghi = json.loads(ghi_settings[0][1])
    assert ghi["TOI"] == {"bat_dau": "18:00", "ket_thuc": "21:00"}
    assert set(ghi) == {"SANG", "CHIEU", "TOI"}, "ghi đè CẢ CỤM"
    # Tài chính 1c: cùng cụm ấy thành giờ ca "từ hôm nay" — ngày cũ giữ giờ cũ.
    tu_nay = [a for s, a in conn.da_ghi if "VALUES" in s and "gio_ca_hieu_luc" in s]
    assert len(tu_nay) == 1 and json.loads(tu_nay[0][2]) == ghi


@pytest.mark.asyncio
async def test_sua_sai_thi_khong_ghi_gi_ca() -> None:
    """Từ chối mà vẫn ghi một phần là để lại cấu hình nửa vời."""
    conn = _Conn(json.dumps({"ca_lam_viec": CA_DANG_DUNG}))
    with pytest.raises(ValidationError) as e:
        await sua_ca_lam_viec(
            body=_yeu_cau(TOI={"bat_dau": "17:30", "ket_thuc": "23:00"}),
            identity=_ai(),
            pool=_Pool(conn),
        )
    assert conn.da_ghi == [], "sai thì không được ghi"
    assert "mở cửa" in str(e.value)


@pytest.mark.asyncio
async def test_ma_ca_la_thi_tu_choi() -> None:
    conn = _Conn(json.dumps({"ca_lam_viec": CA_DANG_DUNG}))
    body = CaLamViecRequest(
        ca_lam_viec={"NUA_DEM": KhungCaRequest(bat_dau="22:00", ket_thuc="23:00")}
    )
    with pytest.raises(ValidationError):
        await sua_ca_lam_viec(body=body, identity=_ai(), pool=_Pool(conn))
    assert conn.da_ghi == []


@pytest.mark.asyncio
async def test_moi_loi_hien_cung_mot_lan() -> None:
    conn = _Conn(json.dumps({"ca_lam_viec": CA_DANG_DUNG}))
    with pytest.raises(ValidationError) as e:
        await sua_ca_lam_viec(
            body=_yeu_cau(
                SANG={"bat_dau": "13:00", "ket_thuc": "08:00"},
                TOI={"bat_dau": "17:30", "ket_thuc": "23:00"},
            ),
            identity=_ai(),
            pool=_Pool(conn),
        )
    cau = str(e.value)
    assert "Sáng" in cau and "Tối" in cau, cau
    assert "\n" in cau, "nhiều lỗi thì ngăn bằng xuống dòng"


@pytest.mark.asyncio
async def test_ghi_ra_dang_nao_thi_doc_lai_dung_dang_ay() -> None:
    """Vòng tròn ghi → đọc. Đây là chỗ lỗi hay nấp nhất.

    Điểm cuối GHI dạng ``{"SANG": {"bat_dau": "08:00", …}}``; `ca_tu_settings`
    ĐỌC dạng đó. Hai bên lệch nhau một chữ — `bat_dau` với `batDau`, hay phút
    thay vì "HH:MM" — thì không có gì đỏ: bản đọc chỉ lặng lẽ lùi về giờ MẶC
    ĐỊNH, và phòng khám vừa khai giờ riêng vẫn chạy giờ của Dr4Women.
    """
    from clinicai.core.shifts import CA_MAC_DINH, ca_tu_settings

    conn = _Conn(json.dumps({"ca_lam_viec": CA_DANG_DUNG}))
    rieng = {
        "SANG": {"bat_dau": "09:00", "ket_thuc": "12:30"},
        "CHIEU": {"bat_dau": "13:30", "ket_thuc": "17:00"},
        "TOI": {"bat_dau": "18:00", "ket_thuc": "21:00"},
    }
    await sua_ca_lam_viec(
        body=CaLamViecRequest(
            ca_lam_viec={m: KhungCaRequest(**k) for m, k in rieng.items()}
        ),
        identity=_ai(),
        pool=_Pool(conn),
    )
    args = _ghi_settings_ca(conn)[0]

    doc_lai = ca_tu_settings(json.dumps({"ca_lam_viec": json.loads(args[1])}))
    assert doc_lai == {
        "SANG": (540, 750),
        "CHIEU": (810, 1020),
        "TOI": (1080, 1260),
    }, doc_lai
    assert doc_lai != CA_MAC_DINH, (
        "đọc ra ĐÚNG giờ mặc định nghĩa là bản đọc đã bỏ qua thứ vừa ghi — "
        "phép đo này không phân biệt được nếu giờ khai trùng giờ mặc định"
    )


def _gio(**doi: tuple[str, str]) -> dict[str, GioMoCuaRequest]:
    cum = {str(t): ("07:00", "22:00") for t in range(7)}
    cum.update(doi)
    return {t: GioMoCuaRequest(mo=m, dong=d) for t, (m, d) in cum.items()}


@pytest.mark.asyncio
async def test_mo_ca_som_cung_luc_noi_gio_mo_cua_thi_luu_ca_hai() -> None:
    """Tuyền 24/09/2026: muốn mở ca sáng 05:00 phải nới cửa CÙNG một lần lưu."""
    conn = _Conn({})
    body = _yeu_cau(SANG={"bat_dau": "05:00", "ket_thuc": "13:00"})
    body.gio_mo_cua = {
        t: GioMoCuaRequest(mo="05:00", dong="22:00") for t in map(str, range(7))
    }
    kq = await sua_ca_lam_viec(body, _ai(), _Pool(conn))
    ghi_gio = [a for sql, a in conn.da_ghi if "'{hours}'" in sql]
    assert len(ghi_gio) == 1
    assert json.loads(ghi_gio[0][1])["1"] == {"open": "05:00", "close": "22:00"}
    assert kq["gio_mo_cua"]["0"] == {"mo": "05:00", "dong": "22:00"}  # type: ignore[index]


@pytest.mark.asyncio
async def test_mo_ca_som_ma_khong_noi_gio_cua_thi_tu_choi() -> None:
    conn = _Conn({})
    body = _yeu_cau(SANG={"bat_dau": "05:00", "ket_thuc": "13:00"})
    with pytest.raises(ValidationError):
        await sua_ca_lam_viec(body, _ai(), _Pool(conn))
    assert conn.da_ghi == []


@pytest.mark.asyncio
async def test_gio_mo_cua_sai_hay_thieu_ngay_thi_khong_ghi_gi() -> None:
    for gio in (
        _gio(**{"3": ("22:00", "07:00")}),
        {k: v for k, v in _gio().items() if k != "0"},
    ):
        conn = _Conn({})
        body = _yeu_cau()
        body.gio_mo_cua = gio
        with pytest.raises(ValidationError):
            await sua_ca_lam_viec(body, _ai(), _Pool(conn))
        assert conn.da_ghi == []
