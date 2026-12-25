"""Liệu trình điều trị nhiều buổi — B1 (mô hình, gắn/gỡ buổi, lịch sử, API).

Mỗi bài dựng MỘT dịch vụ nhóm DIEU_TRI riêng (mã ngẫu nhiên) + khách riêng —
không đụng bảng giá dữ liệu nạp, đổi giá thoải mái. Số # trong tên bài là dòng
của bảng tình huống ``docs/KE-HOACH-LIEU-TRINH.md`` Phần B. Tình huống chạm
tiền (trả trước, phủ buổi, cổng làm, nợ khi về, hoàn) ở
``test_lieu_trinh_tien_db.py`` (B2).
"""

from __future__ import annotations

import asyncio
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import asyncpg
import pytest

from clinicai.api.exceptions import ValidationError
from clinicai.api.identity import ClinicRole, StaffIdentity
from clinicai.core.exceptions import SafetyGateError
from clinicai.services.ho_so_dich_vu import sinh_chi_dinh_dieu_tri
from clinicai.services.hoan_tac_service import HoanTacService
from clinicai.services.lenh_kham_core import LuotKhamConflictError
from clinicai.services.lieu_trinh_service import (
    LieuTrinhService,
    con_lai,
    doc_ds_uuid,
    doc_ghi_chu,
    doc_so_buoi,
    doc_so_ngay,
)
from tests.services.test_luot_kham_service_db import CLINIC, _nguoi

pytest_plugins = ["tests.services.test_luot_kham_service_db"]

#: Giá nhỏ: tiền của bài liệu trình không đẩy dòng của bài báo cáo cuối ngày
#: (cùng DB, cùng ngày) ra khỏi top 10.
GIA = 1_000


async def _nguoi_khong_quyen(conn: asyncpg.Connection, loc: str) -> StaffIdentity:
    """Tài khoản chưa được bật khối nào (preset mặc định nay "mở hết")."""
    sid = await conn.fetchval(
        "INSERT INTO staff (full_name, primary_department, primary_location_id,"
        " is_active) VALUES ('Không quyền', 'CSKH', $1::uuid, true)"
        " RETURNING id::text",
        loc,
    )
    await conn.execute(
        "INSERT INTO clinic_membership (clinic_id, staff_id, role, is_active)"
        " VALUES ($1::uuid, $2::uuid, 'CSKH', true) ON CONFLICT DO NOTHING",
        CLINIC,
        sid,
    )
    return StaffIdentity(
        staff_id=str(sid),
        auth_user_id=str(uuid.uuid4()),
        full_name="Không quyền",
        department="CSKH",
        role=ClinicRole.CSKH,
        clinic_id=CLINIC,
        location_id=loc,
        location_name="Cơ sở test",
    )


def _khoa() -> str:
    return f"lt-{uuid.uuid4().hex}"


@dataclass
class LT:
    pool: asyncpg.Pool
    loc: str
    bac_si: StaffIdentity
    cskh: StaffIdentity
    thu_ngan: StaffIdentity
    le_tan: StaffIdentity
    ma: str
    ten: str
    st: str
    sp: str
    khach: str
    node: str

    @property
    def svc(self) -> LieuTrinhService:
        return LieuTrinhService(self.pool)


async def dung_ca(pool: asyncpg.Pool, gia: int = GIA) -> LT:
    """Dịch vụ Điều trị riêng (bảng giá + loại khám nhóm DIEU_TRI) + một khách."""
    duoi = uuid.uuid4().hex[:8]
    async with pool.acquire() as conn:
        loc = await conn.fetchval(
            "SELECT id::text FROM clinic_location WHERE clinic_id = $1::uuid"
            " AND is_active ORDER BY created_at, id LIMIT 1",
            CLINIC,
        )
        node = await conn.fetchval(
            "SELECT node_code FROM service_type st JOIN service_price sp"
            "   ON sp.id = st.service_price_id"
            " WHERE st.clinic_id = $1::uuid AND st.nhom = 'DIEU_TRI'"
            "   AND sp.node_code IS NOT NULL LIMIT 1",
            CLINIC,
        )
        ma = f"LTDV-{duoi}"
        ten = f"Ghế điện thử {duoi}"
        sp = await conn.fetchval(
            'INSERT INTO service_price (clinic_id, service_code, name, "group",'
            " unit_price, billing_owner, node_code)"
            " VALUES ($1::uuid, $2, $3, 'dich_vu', $4, 'CLINIC', $5)"
            " RETURNING id::text",
            CLINIC,
            ma,
            ten,
            gia,
            node or "DICHVU-THUTHUAT",
        )
        st = await conn.fetchval(
            "INSERT INTO service_type (clinic_id, code, name, is_active, nhom,"
            " service_price_id, di_thang_phong)"
            " VALUES ($1::uuid, $2, $3, true, 'DIEU_TRI', $4::uuid, true)"
            " RETURNING id::text",
            CLINIC,
            f"DT-{duoi}",
            ten,
            sp,
        )
        khach = await conn.fetchval(
            "INSERT INTO patient (clinic_id, patient_code, full_name, location_id,"
            " phone_primary) VALUES ($1::uuid, $2, 'Chị Liệu Trình', $3::uuid,"
            " '0900000000') RETURNING clinic_patient_id::text",
            CLINIC,
            f"LT-{duoi}",
            loc,
        )
        return LT(
            pool=pool,
            loc=str(loc),
            bac_si=await _nguoi(conn, loc, "DOCTOR"),
            cskh=await _nguoi(conn, loc, "CSKH"),
            thu_ngan=await _nguoi(conn, loc, "CASHIER"),
            le_tan=await _nguoi(conn, loc, "RECEPTION"),
            ma=ma,
            ten=ten,
            st=str(st),
            sp=str(sp),
            khach=str(khach),
            node=str(node or "DICHVU-THUTHUAT"),
        )


async def luot(ca: LT, *, dieu_tri: bool = False, ngay_truoc: int = 0) -> str:
    """Một lượt mới của khách (+ phiên khám chính). ``dieu_tri`` = lượt đặt lịch
    Điều trị (loại khám trỏ dịch vụ của ca)."""
    async with ca.pool.acquire() as conn:
        vid = await conn.fetchval(
            "INSERT INTO visit (clinic_id, clinic_patient_id, status,"
            " attending_doctor_id, checked_in_at, service_type_id, created_at)"
            " VALUES ($1::uuid, $2::uuid, 'OPEN', $3::uuid,"
            "         now() - make_interval(days => $5), $4::uuid,"
            "         now() - make_interval(days => $5))"
            " RETURNING visit_id::text",
            CLINIC,
            ca.khach,
            ca.bac_si.staff_id,
            ca.st if dieu_tri else None,
            ngay_truoc,
        )
        await conn.execute(
            "INSERT INTO consultation (clinic_id, visit_id, round_no, kind)"
            " VALUES ($1::uuid, $2::uuid, 1, 'PRIMARY')",
            CLINIC,
            vid,
        )
    return str(vid)


async def chi_dinh(ca: LT, visit: str, chon: str = "SELECTED") -> str:
    """Chỉ định dịch vụ điều trị của ca trong lượt (như bàn khám kê)."""
    return str(
        await ca.pool.fetchval(
            "INSERT INTO service_order (clinic_id, visit_id, consultation_id,"
            " service_code, service_name, node_code, exec_status, recorded_by,"
            " authorized_by, authorized_at, selection_status, routing_status)"
            " SELECT $1::uuid, $2::uuid, c.id, $3, $4, $5, 'authorized', $6::uuid,"
            "        $6::uuid, now(), $7, 'UNASSIGNED'"
            "   FROM consultation c WHERE c.visit_id = $2::uuid AND c.kind = 'PRIMARY'"
            " RETURNING id::text",
            CLINIC,
            visit,
            ca.ma,
            ca.ten,
            ca.node,
            ca.bac_si.staff_id,
            chon,
        )
    )


async def dat_trang_thai(ca: LT, order: str, **cot: Any) -> None:
    sets = ", ".join(f"{k} = ${i + 2}" for i, k in enumerate(cot))
    await ca.pool.execute(
        f"UPDATE service_order SET {sets} WHERE id = $1::uuid", order, *cot.values()
    )


async def lam_xong(ca: LT, order: str) -> None:
    await dat_trang_thai(ca, order, execution_status="COMPLETED")


async def tao(
    ca: LT,
    visit: str,
    so_buoi: int = 10,
    order: str | None = None,
    khach_chon: bool | None = None,
    **kw: Any,
) -> dict[str, Any]:
    """Lập liệu trình. Có ``order`` thì mặc định KHÁCH CHỌN luôn (chỉ định hôm
    nay vào liệu trình) — kịch bản tiền / buổi của các bài; ``khach_chon=False``
    = bác sĩ chỉ đề xuất, chỉ định vẫn là buổi lẻ (Tuyền 09/10/2026)."""
    kq = await ca.svc.tao(
        identity=ca.bac_si,
        visit_id=visit,
        so_buoi=so_buoi,
        service_order_id=order,
        service_code=None if order else ca.ma,
        khach_chon=order is not None if khach_chon is None else khach_chon,
        idempotency_key=_khoa(),
        **kw,
    )
    return dict(kq["lieu_trinh"])


async def doc(ca: LT, lt_id: str) -> dict[str, Any]:
    return await ca.svc.chi_tiet(identity=ca.bac_si, lieu_trinh_id=lt_id)


async def buoi_song(ca: LT, order: str) -> asyncpg.Record | None:
    return await ca.pool.fetchrow(
        "SELECT lieu_trinh_id::text AS lt, buoi_so, tra_truoc FROM lieu_trinh_buoi"
        " WHERE service_order_id = $1::uuid AND go_luc IS NULL",
        order,
    )


async def dang_ky(ca: LT, lt_id: str, so_buoi: int | None = None) -> dict[str, Any]:
    hien = await doc(ca, lt_id)
    kq = await ca.svc.dang_ky(
        identity=ca.cskh,
        lieu_trinh_id=lt_id,
        expected_revision=hien["revision"],
        so_buoi=so_buoi,
        idempotency_key=_khoa(),
    )
    return dict(kq["lieu_trinh"])


# ── Luật thuần: đầu vào rác → rỗng / 422, không 500 ─────────────────────────


@pytest.mark.parametrize("rac", [None, "", "abc", "0", "-3", "201", 1.5, True, [], {}])
def test_doc_so_buoi_rac_tra_rong(rac: Any) -> None:
    assert doc_so_buoi(rac) is None


@pytest.mark.parametrize(
    "rac", [None, "", "x", "-1", "99999", True, "2026-13-45", "14 ngày", [], object()]
)
def test_doc_so_ngay_rac_tra_rong(rac: Any) -> None:
    assert doc_so_ngay(rac) is None


def test_doc_so_ngay_va_so_buoi_hop_le() -> None:
    assert doc_so_ngay("30") == 30 and doc_so_ngay(0) == 0
    assert doc_so_buoi(" 10 ") == 10 and doc_so_buoi(200) == 200


def test_doc_ghi_chu() -> None:
    assert doc_ghi_chu("  ") is None and doc_ghi_chu(None) is None
    assert doc_ghi_chu(" 2 buổi/tuần ") == "2 buổi/tuần"
    with pytest.raises(ValidationError):
        doc_ghi_chu("x" * 1001)
    with pytest.raises(ValidationError):
        doc_ghi_chu(123)


def test_doc_ds_uuid_bo_ma_rac() -> None:
    a, b = str(uuid.uuid4()), str(uuid.uuid4())
    assert doc_ds_uuid(f"{a}, rac,{b},{a},") == [a, b]
    assert doc_ds_uuid(None) == [] and doc_ds_uuid("2026-10-08") == []


def test_con_lai_thuan() -> None:
    d = con_lai(
        {"so_buoi": 10, "da_lam": 3, "da_tra": 5, "dung_tra_truoc": 2, "tra_le": 1}
    )
    assert d == {"con_lai": 7, "con_tra_truoc": 3, "chua_tra": 4}


def test_staging_che_cot_chu_cua_lieu_trinh() -> None:
    """#22: cột chữ tự do của liệu trình nằm trong danh sách che staging."""
    sql = (
        Path(__file__).resolve().parents[3] / "scripts/staging-che-du-lieu.sql"
    ).read_text(encoding="utf-8")
    for bang, cot in [
        ("lieu_trinh", "ghi_chu_lo_trinh"),
        ("lieu_trinh", "ly_do_dung"),
        ("lieu_trinh_lich_su", "ban_cu"),
        ("lieu_trinh_lich_su", "ban_moi"),
    ]:
        assert re.search(rf"\('{bang}', '{cot}', '(chu|json|json_manh)'\)", sql), (
            bang,
            cot,
        )


# ── DB ──────────────────────────────────────────────────────────────────────


@pytest.mark.db
@pytest.mark.asyncio
async def test_1_bac_si_de_xuat_chi_dinh_hom_nay_van_la_buoi_le(
    pool: asyncpg.Pool,
) -> None:
    """Tuyền 09/10: bác sĩ đề xuất 10 buổi từ chỉ định hôm nay → CHỈ đề xuất,
    chỉ định vẫn là buổi lẻ (không "Buổi 1"), khách tick làm hôm nay cũng không
    tự vào lộ trình. [Khách chọn lộ trình] (gắn) → đăng ký + buổi 1 "chưa làm";
    làm xong → "đã làm"; Hoàn tác lần chọn → về buổi lẻ, lộ trình về đề xuất."""
    ca = await dung_ca(pool)
    v = await luot(ca)
    o = await chi_dinh(ca, v, chon="PENDING")
    lt = await tao(ca, v, 10, order=o, khach_chon=False, ghi_chu="2 buổi/tuần")
    assert lt["trang_thai"] == "DE_XUAT" and lt["don_gia"] == GIA
    assert lt["ghi_chu_lo_trinh"] == "2 buổi/tuần" and lt["nguon_order_id"] == o
    assert await buoi_song(ca, o) is None
    await dat_trang_thai(ca, o, selection_status="SELECTED")
    assert await buoi_song(ca, o) is None
    assert (await doc(ca, lt["id"]))["trang_thai"] == "DE_XUAT"
    the = await ca.svc.theo_luot(identity=ca.bac_si, visit_id=v)
    assert [x["id"] for x in the["lieu_trinh"]] == [lt["id"]]
    (c,) = the["chi_dinh"]
    assert c["lieu_trinh_id"] is None and c["chu_buoi"] == ""
    assert c["nut"]["khach_chon"] is True and c["can_chon"] is False

    # Khách chọn lộ trình (tính luôn buổi hôm nay).
    kq = await ca.svc.gan(
        identity=ca.bac_si,
        service_order_id=o,
        lieu_trinh_id=lt["id"],
        idempotency_key=_khoa(),
    )
    assert kq["lieu_trinh"]["trang_thai"] == "DANG_LAM"
    (c,) = (await ca.svc.theo_luot(identity=ca.bac_si, visit_id=v))["chi_dinh"]
    assert (c["lieu_trinh_id"], c["buoi_so"]) == (lt["id"], 1)
    assert c["chu_buoi"] == "Buổi 1/10 · chưa làm"
    await lam_xong(ca, o)
    d = await doc(ca, lt["id"])
    assert (d["da_lam"], d["con_lai"], d["chua_gan"]) == (1, 9, 9)
    the = await ca.svc.theo_luot(identity=ca.bac_si, visit_id=v)
    (c,) = the["chi_dinh"]
    assert c["chu_buoi"] == "Buổi 1/10 · đã làm"
    (x,) = the["lieu_trinh"]
    assert x["hoan_tac"] is not None and x["hoan_tac"]["hanh_dong"] == "DANG_KY"

    # Hoàn tác lần khách chọn: buổi hôm nay về buổi lẻ, lộ trình về đề xuất.
    await ca.svc.hoan_tac(
        identity=ca.bac_si,
        lieu_trinh_id=lt["id"],
        lich_su_id=x["hoan_tac"]["lich_su_id"],
        expected_revision=x["revision"],
        idempotency_key=_khoa(),
    )
    assert await buoi_song(ca, o) is None
    d = await doc(ca, lt["id"])
    assert (d["trang_thai"], d["da_lam"]) == ("DE_XUAT", 0)


@pytest.mark.db
@pytest.mark.asyncio
async def test_staging_0910_de_xuat_chua_lam_luot_dieu_tri_la_buoi_le(
    pool: asyncpg.Pool,
) -> None:
    """Ca staging 09/10 (khách ec698aca): lượt khám, bác sĩ đề xuất 4 buổi từ
    chỉ định Ghế điện CHƯA làm; khách đặt lượt Điều trị cùng dịch vụ → chỉ định
    ở lượt ấy là BUỔI LẺ (trước: tự thành "Buổi 2/4"). Khách chọn lộ trình ở
    lượt Điều trị, làm xong → "Buổi 1/4 · đã làm"."""
    ca = await dung_ca(pool)
    v1 = await luot(ca, ngay_truoc=1)
    o1 = await chi_dinh(ca, v1)
    lt = await tao(ca, v1, 4, order=o1, khach_chon=False)
    v2 = await luot(ca, dieu_tri=True)
    async with pool.acquire() as conn, conn.transaction():
        o2 = await sinh_chi_dinh_dieu_tri(
            conn, clinic_id=CLINIC, visit_id=v2, nguoi_bam=None
        )
    assert o2 is not None and await buoi_song(ca, o2) is None
    chip = await ca.svc.chip(identity=ca.le_tan, visit_ids=v2)
    assert chip["chi_dinh"] == {}
    await ca.svc.gan(
        identity=ca.bac_si,
        service_order_id=o2,
        lieu_trinh_id=lt["id"],
        idempotency_key=_khoa(),
    )
    await lam_xong(ca, o2)
    chip = await ca.svc.chip(identity=ca.le_tan, visit_ids=v2)
    assert chip["chi_dinh"][o2]["chu"] == "Buổi 1/4 · đã làm"
    d = await doc(ca, lt["id"])
    assert (d["trang_thai"], d["da_lam"], d["con_lai"]) == ("DANG_LAM", 1, 3)


@pytest.mark.db
@pytest.mark.asyncio
async def test_so_buoi_theo_thu_tu_lam_xong(pool: asyncpg.Pool) -> None:
    """Số buổi HIỆN = thứ tự làm xong: buổi gắn trước mà chưa làm đứng SAU buổi
    gắn sau đã làm; hoàn tác Xong → số lùi lại."""
    ca = await dung_ca(pool)
    v1 = await luot(ca, ngay_truoc=2)
    o1 = await chi_dinh(ca, v1)
    lt = await tao(ca, v1, 4, order=o1)  # khách chọn — o1 gắn trước, chưa làm
    v2 = await luot(ca)
    o2 = await chi_dinh(ca, v2)  # tự gắn (liệu trình đang làm)
    assert (await buoi_song(ca, o2))["lt"] == lt["id"]  # type: ignore[index]
    await lam_xong(ca, o2)
    buoi = {b["order_id"]: b for b in (await doc(ca, lt["id"]))["buoi"]}
    assert (buoi[o2]["buoi_so"], buoi[o2]["da_lam"]) == (1, True)
    assert (buoi[o1]["buoi_so"], buoi[o1]["da_lam"]) == (2, False)
    await dat_trang_thai(ca, o2, execution_status="PENDING")
    buoi = {b["order_id"]: b for b in (await doc(ca, lt["id"]))["buoi"]}
    assert {buoi[o1]["buoi_so"], buoi[o2]["buoi_so"]} == {1, 2}
    assert not buoi[o1]["da_lam"] and not buoi[o2]["da_lam"]


@pytest.mark.db
@pytest.mark.asyncio
async def test_chi_de_xuat_khong_lam_hom_nay(pool: asyncpg.Pool) -> None:
    """Nút "Chỉ đề xuất, không làm hôm nay": không chỉ định, thẻ lượt vẫn hiện."""
    ca = await dung_ca(pool)
    v = await luot(ca)
    lt = await tao(ca, v, 6)
    assert lt["trang_thai"] == "DE_XUAT" and lt["buoi"] == []
    assert (
        await pool.fetchval("SELECT count(*) FROM service_order WHERE visit_id = $1", v)
        == 0
    )
    the = await ca.svc.theo_luot(identity=ca.bac_si, visit_id=v)
    assert [x["id"] for x in the["lieu_trinh"]] == [lt["id"]]


@pytest.mark.db
@pytest.mark.asyncio
async def test_4_khach_tu_choi_hom_nay_buoi_go_lt_ve_de_xuat_hien_cskh(
    pool: asyncpg.Pool,
) -> None:
    """#4: bác sĩ chỉ đề xuất, khách không làm hôm nay (NOT_SELECTED) → LT ở
    DE_XUAT → danh sách CSKH. Khách đã chọn lộ trình mà bỏ buổi hôm nay → buổi
    gỡ (không đếm), chọn lại → gắn lại đúng liệu trình."""
    ca = await dung_ca(pool)
    v = await luot(ca)
    o = await chi_dinh(ca, v, chon="PENDING")
    lt = await tao(ca, v, 10, order=o, khach_chon=False)
    await dat_trang_thai(ca, o, selection_status="NOT_SELECTED")
    d = await doc(ca, lt["id"])
    assert d["trang_thai"] == "DE_XUAT" and d["so_gan"] == 0
    ds = await ca.svc.cskh(identity=ca.cskh, loai="de_xuat")
    assert lt["id"] in [x["id"] for x in ds["lieu_trinh"]]

    ca2 = await dung_ca(pool)
    v2 = await luot(ca2)
    o2 = await chi_dinh(ca2, v2, chon="PENDING")
    lt2 = await tao(ca2, v2, 10, order=o2)
    await dat_trang_thai(ca2, o2, selection_status="NOT_SELECTED")
    assert await buoi_song(ca2, o2) is None
    assert (await doc(ca2, lt2["id"]))["so_gan"] == 0
    await dat_trang_thai(ca2, o2, selection_status="SELECTED")
    b = await buoi_song(ca2, o2)
    assert b is not None and b["lt"] == lt2["id"]


@pytest.mark.db
@pytest.mark.asyncio
async def test_5_cskh_dang_ky_1_buoi_hoac_ca_lo_trinh(pool: asyncpg.Pool) -> None:
    """#5: CSKH [Đăng ký] → DANG_LAM (Q3: không thu gì ở đây)."""
    ca = await dung_ca(pool)
    v = await luot(ca)
    lt = await tao(ca, v, 10)
    moi = await dang_ky(ca, lt["id"], so_buoi=1)
    assert moi["trang_thai"] == "DANG_LAM" and moi["so_buoi"] == 1
    assert moi["dang_ky_boi"] == ca.cskh.full_name
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM payment_cycle WHERE visit_id = $1::uuid", v
        )
        == 0
    )
    ca2 = await dung_ca(pool)
    v2 = await luot(ca2)
    lt2 = await tao(ca2, v2, 10)
    assert (await dang_ky(ca2, lt2["id"]))["so_buoi"] == 10
    # Người không có khối y khoa / trưởng ca không đề xuất được.
    async with pool.acquire() as conn:
        la = await _nguoi_khong_quyen(conn, ca.loc)
    with pytest.raises(SafetyGateError):
        await ca.svc.tao(
            identity=la,
            visit_id=v,
            so_buoi=3,
            service_code=ca.ma,
            idempotency_key=_khoa(),
        )


@pytest.mark.db
@pytest.mark.asyncio
async def test_6_19_dat_lich_dieu_tri_check_in_tu_gan_buoi_ke(
    pool: asyncpg.Pool,
) -> None:
    """#6/#19: lượt đặt lịch Điều trị (không qua bàn khám) → consumer sinh chỉ
    định → trigger gắn buổi kế của liệu trình đang làm."""
    ca = await dung_ca(pool)
    v1 = await luot(ca, ngay_truoc=7)
    o1 = await chi_dinh(ca, v1)
    lt = await tao(ca, v1, 10, order=o1)
    await lam_xong(ca, o1)
    v2 = await luot(ca, dieu_tri=True)
    async with pool.acquire() as conn, conn.transaction():
        o2 = await sinh_chi_dinh_dieu_tri(
            conn, clinic_id=CLINIC, visit_id=v2, nguoi_bam=None
        )
    assert o2 is not None
    b = await buoi_song(ca, o2)
    assert b is not None and (b["lt"], b["buoi_so"]) == (lt["id"], 2)
    chip = await ca.svc.chip(identity=ca.le_tan, visit_ids=f"{v2},rac")
    assert chip["chi_dinh"][o2]["buoi_so"] == 2
    assert chip["chi_dinh"][o2]["so_buoi"] == 10
    assert [x["lieu_trinh_id"] for x in chip["khach"][v2]] == [lt["id"]]


@pytest.mark.db
@pytest.mark.asyncio
async def test_de_xuat_tu_buoi_sau_lan_sau_den_khach_chon_moi_vao(
    pool: asyncpg.Pool,
) -> None:
    """Lộ trình "tính từ buổi sau": hôm nay bác sĩ chỉ đề xuất → lần sau đặt lịch
    Điều trị đến, chỉ định là BUỔI LẺ (đề xuất không tự gắn — Tuyền 09/10); thẻ
    mời [Khách chọn lộ trình]; chọn → buổi 1, DANG_LAM."""
    ca = await dung_ca(pool)
    v1 = await luot(ca, ngay_truoc=3)
    lt = await tao(ca, v1, 5)
    assert lt["trang_thai"] == "DE_XUAT"
    v2 = await luot(ca, dieu_tri=True)
    async with pool.acquire() as conn, conn.transaction():
        o = await sinh_chi_dinh_dieu_tri(
            conn, clinic_id=CLINIC, visit_id=v2, nguoi_bam=None
        )
    assert o is not None and await buoi_song(ca, o) is None
    await dat_trang_thai(ca, o, selection_status="SELECTED")
    assert await buoi_song(ca, o) is None
    (c,) = (await ca.svc.theo_luot(identity=ca.bac_si, visit_id=v2))["chi_dinh"]
    assert c["nut"]["khach_chon"] is True
    await ca.svc.gan(
        identity=ca.bac_si,
        service_order_id=o,
        lieu_trinh_id=lt["id"],
        idempotency_key=_khoa(),
    )
    b = await buoi_song(ca, o)
    assert b is not None and (b["lt"], b["buoi_so"]) == (lt["id"], 1)
    assert (await doc(ca, lt["id"]))["trang_thai"] == "DANG_LAM"


@pytest.mark.db
@pytest.mark.asyncio
async def test_tu_gan_dang_lam_truoc_de_xuat_hai_de_xuat_bat_chon(
    pool: asyncpg.Pool,
) -> None:
    """Ứng viên tự gắn: 1 DANG_LAM + 1 DE_XUAT → vào DANG_LAM; chỉ có đề xuất
    → không tự gắn, không bắt chọn — thẻ mời [Khách chọn lộ trình]."""
    ca = await dung_ca(pool)
    v = await luot(ca, ngay_truoc=5)
    dang = await tao(ca, v, 10)
    await dang_ky(ca, dang["id"])
    await tao(ca, v, 4)
    o = await chi_dinh(ca, await luot(ca))
    assert (await buoi_song(ca, o))["lt"] == dang["id"]  # type: ignore[index]

    ca2 = await dung_ca(pool)
    v0 = await luot(ca2, ngay_truoc=5)
    a = await tao(ca2, v0, 10)
    b = await tao(ca2, v0, 4)
    v2 = await luot(ca2)
    o2 = await chi_dinh(ca2, v2)
    assert await buoi_song(ca2, o2) is None
    the = await ca2.svc.theo_luot(identity=ca2.bac_si, visit_id=v2)
    (c,) = the["chi_dinh"]
    assert c["can_chon"] is False and c["nut"]["khach_chon"] is True
    assert {u["id"] for u in c["ung_vien"]} == {a["id"], b["id"]}


@pytest.mark.db
@pytest.mark.asyncio
async def test_luot_dieu_tri_mot_buoi_quay_ra_hoa_don_dung_gia(
    pool: asyncpg.Pool,
) -> None:
    """Đặt lịch Điều trị, làm 1 buổi lẻ (không lộ trình): khách lên quầy thu
    dịch vụ với đúng MỘT dòng giá dịch vụ đã tick, không phí khám."""
    from clinicai.services.cashier_board_service import CashierBoardService

    ca = await dung_ca(pool, gia=1_234)
    v = await luot(ca, dieu_tri=True)
    async with pool.acquire() as conn, conn.transaction():
        o = await sinh_chi_dinh_dieu_tri(
            conn, clinic_id=CLINIC, visit_id=v, nguoi_bam=None
        )
    assert o is not None and await buoi_song(ca, o) is None
    b = await CashierBoardService(pool).board(identity=ca.thu_ngan, modes=["dich_vu"])
    (item,) = [i for i in b["items"] if i["visit_id"] == v]
    qt = item["quay_thu"]
    tien = [d for d in qt["phong_kham"] if d.get("gia")]
    assert [(d["id"], d["gia"], d["chon"], d["sua_duoc"]) for d in tien] == [
        (o, 1_234, True, True)
    ]
    assert qt["tong"] == 1_234 and qt["thu_duoc"] is True
    assert item["cho_thu"] is True and item["tick_lai"] is False
    # Chỉ định còn chờ chọn (không phí khám) KHÔNG được coi là đã thu — trước
    # đây màn ghi "Đã thu · Không còn khoản nào phải thu" (staging 08/10).
    assert (v, "dich_vu") not in {(p["visit_id"], p["kind"]) for p in b["paid"]}

    # Bỏ tick dịch vụ duy nhất → hoá đơn rỗng, rời "chờ thu" — nhưng khối
    # "Khách đã bỏ dịch vụ" còn tick lại được (thao tác hoàn tác được).
    async def cua_luot() -> list[tuple[bool, bool]]:
        b = await CashierBoardService(pool).board(
            identity=ca.thu_ngan, modes=["dich_vu"]
        )
        cua_v = [i for i in b["items"] if i["visit_id"] == v]
        return [(i["cho_thu"], i["tick_lai"]) for i in cua_v]

    await dat_trang_thai(ca, o, selection_status="NOT_SELECTED")
    assert await cua_luot() == [(False, True)]
    await dat_trang_thai(ca, o, selection_status="SELECTED")
    assert await cua_luot() == [(True, False)]
    # Khách đã về: không còn gì để thu hay tick lại → lượt rời hẳn bảng quầy
    # (25/12/2026, `quay_gon.bo_luot_khong_hien`).
    await dat_trang_thai(ca, o, selection_status="NOT_SELECTED")
    await pool.execute(
        "UPDATE visit SET closed_at = now() WHERE visit_id = $1::uuid", v
    )
    assert await cua_luot() == []


@pytest.mark.db
@pytest.mark.asyncio
async def test_luot_dieu_tri_thu_mot_hoa_don_o_quay(pool: asyncpg.Pool) -> None:
    """Quầy một hoá đơn: lượt Điều trị chỉ có chỉ định chờ chọn → [Đã nhận đủ]
    chốt lựa chọn + thu đúng giá trong một lệnh → lượt hết nợ, rời chờ thu."""
    from clinicai.services.cashier_board_service import CashierBoardService
    from clinicai.services.payment_service import PaymentService

    ca = await dung_ca(pool, gia=2_345)
    v = await luot(ca, dieu_tri=True)
    async with pool.acquire() as conn, conn.transaction():
        o = await sinh_chi_dinh_dieu_tri(
            conn, clinic_id=CLINIC, visit_id=v, nguoi_bam=None
        )
    assert o is not None
    bang = CashierBoardService(pool)
    b = await bang.board(identity=ca.thu_ngan, modes=["dich_vu"])
    (item,) = [i for i in b["items"] if i["visit_id"] == v]
    qt = item["quay_thu"]
    await PaymentService(pool).record_payment(
        visit_id=v,
        kind="dich_vu",
        amount=qt["tong"],
        clinic_patient_id=None,
        identity=ca.thu_ngan,
        bill_revision=qt["revision"],
        method="CASH",
        idempotency_key=_khoa(),
        chon={
            "order_ids_seen": qt["lua_chon"]["order_ids_seen"],
            "selected_order_ids": [o],
            "expected_selection_revision": qt["lua_chon"]["revision"],
        },
        quay="dich_vu",
    )
    assert (
        await pool.fetchval(
            "SELECT sum(line_total) FROM payment_bill_line WHERE visit_id = $1::uuid",
            v,
        )
        == 2_345
    )
    b = await bang.board(identity=ca.thu_ngan, modes=["dich_vu"])
    (item,) = [i for i in b["items"] if i["visit_id"] == v]
    assert item["cho_thu"] is False
    assert (v, "dich_vu") in {(p["visit_id"], p["kind"]) for p in b["paid"]}


@pytest.mark.db
@pytest.mark.asyncio
async def test_7_huy_chi_dinh_buoi_tra_ve(pool: asyncpg.Pool) -> None:
    """#7 (phần buổi): bỏ chỉ định bằng lệnh thật → buổi gỡ, số buổi trả về."""
    ca = await dung_ca(pool)
    v = await luot(ca)
    o = await chi_dinh(ca, v)
    lt = await tao(ca, v, 10, order=o)
    await HoanTacService(pool).huy_chi_dinh(
        order_id=o, identity=ca.bac_si, ly_do="Khách về không làm"
    )
    assert await buoi_song(ca, o) is None
    d = await doc(ca, lt["id"])
    assert d["so_gan"] == 0 and [b["go_cach"] for b in d["buoi"]] == ["TU_DONG"]
    # Lượt sau buổi kế lại là buổi 1 (số không bị chiếm bởi buổi đã gỡ).
    await dang_ky(ca, lt["id"])
    v2 = await luot(ca)
    o2 = await chi_dinh(ca, v2)
    assert (await buoi_song(ca, o2))["buoi_so"] == 1  # type: ignore[index]


@pytest.mark.db
@pytest.mark.asyncio
async def test_xong_buoi_bao_tin_lieu_trinh_cho_man(pool: asyncpg.Pool) -> None:
    """Bấm thử staging 09/10: [Xong] một buổi mà kế hoạch không đổi → hàm tính
    lại bỏ UPDATE vô ích → trước đây KHÔNG có tin `lieu_trinh`, dải lộ trình
    đứng "Đã làm 0/6" tới khi tải lại. Giờ luôn có tin."""
    import json

    ca = await dung_ca(pool)
    v = await luot(ca)
    o = await chi_dinh(ca, v)
    await tao(ca, v, 6, order=o)
    tin: list[str] = []
    nghe = await pool.acquire()
    try:

        def bat(*a: Any) -> None:
            tin.append(json.loads(a[3])["t"])

        await nghe.add_listener("clinicai_changes", bat)
        await lam_xong(ca, o)
        for _ in range(20):
            if "lieu_trinh" in tin:
                break
            await asyncio.sleep(0.05)
    finally:
        await nghe.remove_listener("clinicai_changes", bat)
        await pool.release(nghe)
    assert "lieu_trinh" in tin, tin
    assert (await doc(ca, (await buoi_song(ca, o))["lt"]))["da_lam"] == 1  # type: ignore[index]


@pytest.mark.db
@pytest.mark.asyncio
async def test_8_hoan_tac_xong_buoi_dem_da_lam_giam(pool: asyncpg.Pool) -> None:
    """#8: Xong buổi cuối → XONG; hoàn tác Xong → đếm giảm, về DANG_LAM."""
    ca = await dung_ca(pool)
    v = await luot(ca)
    o = await chi_dinh(ca, v)
    lt = await tao(ca, v, 1, order=o)
    await lam_xong(ca, o)
    d = await doc(ca, lt["id"])
    assert (d["trang_thai"], d["da_lam"]) == ("XONG", 1)
    await dat_trang_thai(ca, o, execution_status="IN_PROGRESS")
    d = await doc(ca, lt["id"])
    assert (d["trang_thai"], d["da_lam"]) == ("DANG_LAM", 0)
    hs = await ca.svc.lich_su(identity=ca.bac_si, lieu_trinh_id=lt["id"])
    hanh = [x["hanh_dong"] for x in hs["dong"] if x["loai"] == "SUA"]
    assert hanh[:2] == ["TU_TRANG_THAI", "TU_TRANG_THAI"] and hanh[-1] == "TAO"


@pytest.mark.db
@pytest.mark.asyncio
async def test_10_doi_gia_bang_gia_giu_don_gia_chot(pool: asyncpg.Pool) -> None:
    """#10: đổi giá bảng giá giữa liệu trình → LT giữ đơn giá chốt; LT mới giá mới."""
    ca = await dung_ca(pool)
    v = await luot(ca)
    lt = await tao(ca, v, 5)
    await pool.execute(
        "UPDATE service_price SET unit_price = 550000 WHERE id = $1::uuid", ca.sp
    )
    assert (await doc(ca, lt["id"]))["don_gia"] == GIA
    lt2 = await tao(ca, v, 3)
    assert lt2["don_gia"] == 550_000


@pytest.mark.db
@pytest.mark.asyncio
async def test_11_giam_so_buoi_duoi_so_gan_bi_chan_co_cau(pool: asyncpg.Pool) -> None:
    """#11 (phần buổi): giảm số buổi dưới số buổi đang gắn → 409 có câu; không
    khoá — gỡ buổi rồi giảm được. (Dưới số ĐÃ TRẢ: bài B2.)"""
    ca = await dung_ca(pool)
    v = await luot(ca)
    o1 = await chi_dinh(ca, v)
    lt = await tao(ca, v, 3, order=o1)
    await dang_ky(ca, lt["id"])
    v2 = await luot(ca)
    o2 = await chi_dinh(ca, v2)
    hien = await doc(ca, lt["id"])
    assert hien["so_gan"] == 2
    with pytest.raises(LuotKhamConflictError) as e:
        await ca.svc.dieu_chinh(
            identity=ca.bac_si,
            lieu_trinh_id=lt["id"],
            expected_revision=hien["revision"],
            so_buoi=1,
            idempotency_key=_khoa(),
        )
    assert e.value.error_code == "SO_BUOI_DUOI_SO_GAN"
    await ca.svc.go(
        identity=ca.bac_si,
        service_order_id=o2,
        expected_lieu_trinh_id=lt["id"],
        idempotency_key=_khoa(),
    )
    hien = await doc(ca, lt["id"])
    kq = await ca.svc.dieu_chinh(
        identity=ca.bac_si,
        lieu_trinh_id=lt["id"],
        expected_revision=hien["revision"],
        so_buoi=1,
        idempotency_key=_khoa(),
    )
    assert kq["lieu_trinh"]["so_buoi"] == 1


@pytest.mark.db
@pytest.mark.asyncio
async def test_13_lam_qua_so_buoi_tu_them_buoi_co_lich_su(pool: asyncpg.Pool) -> None:
    """#13: buổi thứ N+1 gắn vào → số buổi +1 tự động, có dòng lịch sử."""
    ca = await dung_ca(pool)
    v = await luot(ca)
    o1 = await chi_dinh(ca, v)
    lt = await tao(ca, v, 1, order=o1)
    v2 = await luot(ca)
    o2 = await chi_dinh(ca, v2)  # buổi 1 chưa xong → LT vẫn DANG_LAM
    b = await buoi_song(ca, o2)
    assert b is not None and b["buoi_so"] == 2
    d = await doc(ca, lt["id"])
    assert d["so_buoi"] == 2
    hs = await ca.svc.lich_su(identity=ca.bac_si, lieu_trinh_id=lt["id"])
    tu = [x for x in hs["dong"] if x.get("hanh_dong") == "TU_THEM_BUOI"]
    assert tu and tu[0]["ban_cu"]["so_buoi"] == 1 and tu[0]["ban_moi"]["so_buoi"] == 2
    # Gắn TAY vào liệu trình đã Xong → mở lại thành đang làm + thêm buổi.
    await lam_xong(ca, o1)
    await lam_xong(ca, o2)
    assert (await doc(ca, lt["id"]))["trang_thai"] == "XONG"
    v3 = await luot(ca)
    o3 = await chi_dinh(ca, v3)
    assert await buoi_song(ca, o3) is None  # không tự gắn vào liệu trình đã xong
    kq = await ca.svc.gan(
        identity=ca.bac_si,
        service_order_id=o3,
        lieu_trinh_id=lt["id"],
        idempotency_key=_khoa(),
    )
    assert kq["lieu_trinh"]["so_buoi"] == 3
    assert kq["lieu_trinh"]["trang_thai"] == "DANG_LAM"


@pytest.mark.db
@pytest.mark.asyncio
async def test_14_ke_lai_cung_dich_vu_gan_lt_cu_muon_moi_bam_ro(
    pool: asyncpg.Pool,
) -> None:
    """#14: bác sĩ kê lại cùng dịch vụ khi LT đang chạy → gắn LT cũ; lập LT mới
    từ chỉ định ấy phải xác nhận tách."""
    ca = await dung_ca(pool)
    v = await luot(ca)
    o1 = await chi_dinh(ca, v)
    lt = await tao(ca, v, 10, order=o1)
    v2 = await luot(ca)
    o2 = await chi_dinh(ca, v2)
    assert (await buoi_song(ca, o2))["lt"] == lt["id"]  # type: ignore[index]
    with pytest.raises(LuotKhamConflictError) as e:
        await tao(ca, v2, 5, order=o2)
    assert e.value.error_code == "DA_GAN_LIEU_TRINH"
    assert e.value.chi_tiet == {"lieu_trinh_id": lt["id"]}
    moi = await tao(ca, v2, 5, order=o2, tach_khoi_lieu_trinh_cu=True)
    b = await buoi_song(ca, o2)
    assert b is not None and (b["lt"], b["buoi_so"]) == (moi["id"], 1)
    cu = await doc(ca, lt["id"])
    assert [x["go_cach"] for x in cu["buoi"] if not x["song"]] == ["CHUYEN"]


@pytest.mark.db
@pytest.mark.asyncio
async def test_15_hai_lt_cung_dich_vu_khong_tu_gan_the_bat_chon(
    pool: asyncpg.Pool,
) -> None:
    """#15: 2 LT đang làm cùng dịch vụ → chỉ định mới không tự gắn; thẻ bắt chọn."""
    ca = await dung_ca(pool)
    v = await luot(ca)
    a = await tao(ca, v, 10)
    b = await tao(ca, v, 4)
    await dang_ky(ca, a["id"])
    await dang_ky(ca, b["id"])
    v2 = await luot(ca)
    o = await chi_dinh(ca, v2)
    assert await buoi_song(ca, o) is None
    the = await ca.svc.theo_luot(identity=ca.bac_si, visit_id=v2)
    (c,) = the["chi_dinh"]
    assert c["can_chon"] is True and c["nut"]["khach_chon"] is False
    assert {u["id"] for u in c["ung_vien"]} == {a["id"], b["id"]}
    kq = await ca.svc.gan(
        identity=ca.bac_si,
        service_order_id=o,
        lieu_trinh_id=b["id"],
        idempotency_key=_khoa(),
    )
    assert kq["changed"] and (await buoi_song(ca, o))["lt"] == b["id"]  # type: ignore[index]
    # Màn cầm bản cũ (tưởng chưa gắn) → 409, không gắn chồng.
    with pytest.raises(LuotKhamConflictError) as e:
        await ca.svc.gan(
            identity=ca.bac_si,
            service_order_id=o,
            lieu_trinh_id=a["id"],
            idempotency_key=_khoa(),
        )
    assert e.value.error_code == "STALE_LIEU_TRINH"


@pytest.mark.db
@pytest.mark.asyncio
async def test_17_hoan_tac_bo_chi_dinh_gan_lai(pool: asyncpg.Pool) -> None:
    """#17 (phần buổi): bỏ rồi hoàn tác bỏ → gắn lại đúng liệu trình; gỡ TAY
    thì hoàn tác trạng thái không tự gắn lại."""
    ca = await dung_ca(pool)
    v = await luot(ca)
    o = await chi_dinh(ca, v)
    lt = await tao(ca, v, 10, order=o)
    await dat_trang_thai(ca, o, exec_status="cancelled", execution_status="CANCELLED")
    assert await buoi_song(ca, o) is None
    await dat_trang_thai(ca, o, exec_status="authorized", execution_status="PENDING")
    b = await buoi_song(ca, o)
    assert b is not None and b["lt"] == lt["id"] and b["buoi_so"] == 1
    await ca.svc.go(
        identity=ca.bac_si,
        service_order_id=o,
        expected_lieu_trinh_id=lt["id"],
        idempotency_key=_khoa(),
    )
    await dat_trang_thai(ca, o, selection_status="NOT_SELECTED")
    await dat_trang_thai(ca, o, selection_status="SELECTED")
    assert await buoi_song(ca, o) is None


@pytest.mark.db
@pytest.mark.asyncio
async def test_dung_mo_lai_lich_su_hoan_tac_revision(pool: asyncpg.Pool) -> None:
    """Dừng (không tự gắn buổi mới) → mở lại; mọi lệnh có lịch sử + Hoàn tác;
    cầm bản cũ → 409; bấm lại cùng khoá → cùng kết quả, không ghi hai lần."""
    ca = await dung_ca(pool)
    v = await luot(ca)
    lt = await tao(ca, v, 10)
    lt = await dang_ky(ca, lt["id"])
    rev = lt["revision"]
    khoa = _khoa()
    kq = await ca.svc.dung(
        identity=ca.bac_si,
        lieu_trinh_id=lt["id"],
        expected_revision=rev,
        ly_do="Khách chuyển nơi khác",
        idempotency_key=khoa,
    )
    lai = await ca.svc.dung(
        identity=ca.bac_si,
        lieu_trinh_id=lt["id"],
        expected_revision=rev,
        ly_do="Khách chuyển nơi khác",
        idempotency_key=khoa,
    )
    assert lai == kq and kq["lieu_trinh"]["trang_thai"] == "DUNG"
    with pytest.raises(LuotKhamConflictError) as e:
        await ca.svc.dieu_chinh(
            identity=ca.bac_si,
            lieu_trinh_id=lt["id"],
            expected_revision=rev,
            ghi_chu="bản cũ",
            idempotency_key=_khoa(),
        )
    assert e.value.error_code == "STALE_LIEU_TRINH"
    v2 = await luot(ca)
    o = await chi_dinh(ca, v2)
    assert await buoi_song(ca, o) is None  # đã dừng: không tự gắn
    with pytest.raises(LuotKhamConflictError) as e:
        await ca.svc.gan(
            identity=ca.bac_si,
            service_order_id=o,
            lieu_trinh_id=lt["id"],
            idempotency_key=_khoa(),
        )
    assert e.value.error_code == "LIEU_TRINH_DA_DUNG"
    # Hoàn tác lần Dừng = mở lại.
    hs = await ca.svc.lich_su(identity=ca.bac_si, lieu_trinh_id=lt["id"])
    (dong_dung,) = [x for x in hs["dong"] if x.get("hoan_tac_duoc")]
    assert dong_dung["hanh_dong"] == "DUNG"
    kq = await ca.svc.hoan_tac(
        identity=ca.bac_si,
        lieu_trinh_id=lt["id"],
        lich_su_id=dong_dung["id"],
        expected_revision=hs["revision"],
        idempotency_key=_khoa(),
    )
    assert kq["lieu_trinh"]["trang_thai"] == "DANG_LAM"
    assert kq["lieu_trinh"]["ly_do_dung"] is None
    # Dòng cũ không còn là mới nhất → không hoàn tác lại được.
    with pytest.raises(LuotKhamConflictError) as e:
        await ca.svc.hoan_tac(
            identity=ca.bac_si,
            lieu_trinh_id=lt["id"],
            lich_su_id=dong_dung["id"],
            expected_revision=kq["lieu_trinh"]["revision"],
            idempotency_key=_khoa(),
        )
    assert e.value.error_code == "KHONG_HOAN_TAC_DUOC"
    # Lịch sử chỉ thêm.
    with pytest.raises(asyncpg.PostgresError):
        await pool.execute(
            "DELETE FROM lieu_trinh_lich_su WHERE lieu_trinh_id = $1::uuid", lt["id"]
        )
    # Điều chỉnh ghi chú → hoàn tác trả ghi chú cũ.
    hien = await doc(ca, lt["id"])
    kq = await ca.svc.dieu_chinh(
        identity=ca.bac_si,
        lieu_trinh_id=lt["id"],
        expected_revision=hien["revision"],
        ghi_chu="3 buổi/tuần",
        so_buoi=12,
        idempotency_key=_khoa(),
    )
    assert (kq["lieu_trinh"]["so_buoi"], kq["lieu_trinh"]["ghi_chu_lo_trinh"]) == (
        12,
        "3 buổi/tuần",
    )
    hs = await ca.svc.lich_su(identity=ca.bac_si, lieu_trinh_id=lt["id"])
    (moi,) = [x for x in hs["dong"] if x.get("hoan_tac_duoc")]
    kq = await ca.svc.hoan_tac(
        identity=ca.bac_si,
        lieu_trinh_id=lt["id"],
        lich_su_id=moi["id"],
        expected_revision=hs["revision"],
        idempotency_key=_khoa(),
    )
    assert (kq["lieu_trinh"]["so_buoi"], kq["lieu_trinh"]["ghi_chu_lo_trinh"]) == (
        10,
        None,
    )


@pytest.mark.db
@pytest.mark.asyncio
async def test_cskh_dang_do_qua_x_ngay_chua_quay_lai(pool: asyncpg.Pool) -> None:
    """ "Đang dở, quá X ngày chưa quay lại": buổi cuối 20 ngày trước, không còn
    buổi chờ làm, không có lịch hẹn → có trong danh sách 14 ngày, không có ở 30."""
    ca = await dung_ca(pool)
    v = await luot(ca, ngay_truoc=20)
    o = await chi_dinh(ca, v)
    lt = await tao(ca, v, 10, order=o)
    await lam_xong(ca, o)
    ds = await ca.svc.cskh(identity=ca.cskh, loai="dang_do", qua_ngay="14")
    hit = [x for x in ds["lieu_trinh"] if x["id"] == lt["id"]]
    assert hit and hit[0]["ten_khach"] == "Chị Liệu Trình" and hit[0]["con_lai"] == 9
    ds = await ca.svc.cskh(identity=ca.cskh, loai="dang_do", qua_ngay=30)
    assert lt["id"] not in [x["id"] for x in ds["lieu_trinh"]]
    # Rác ở ô số ngày → mặc định 14, không 500.
    ds = await ca.svc.cskh(identity=ca.cskh, loai="dang_do", qua_ngay="mười bốn")
    assert ds["qua_ngay"] == 14
    with pytest.raises(ValidationError):
        await ca.svc.cskh(identity=ca.cskh, loai="khac")


@pytest.mark.db
@pytest.mark.asyncio
async def test_9_hai_phong_cung_gan_mot_lt_khong_trung_so_buoi(
    pool: asyncpg.Pool,
) -> None:
    """Hai chỉ định cùng liệu trình tạo đồng thời (hai giao dịch) → xếp hàng
    sau dòng liệu trình: hai buổi khác số, không trùng, không mất buổi."""
    ca = await dung_ca(pool)
    v = await luot(ca)
    lt = await tao(ca, v, 10)
    await dang_ky(ca, lt["id"])
    v1, v2 = await luot(ca), await luot(ca)
    o1, o2 = await asyncio.gather(chi_dinh(ca, v1), chi_dinh(ca, v2))
    so = sorted(
        [
            (await buoi_song(ca, o1))["buoi_so"],  # type: ignore[index]
            (await buoi_song(ca, o2))["buoi_so"],  # type: ignore[index]
        ]
    )
    assert so == [1, 2]
