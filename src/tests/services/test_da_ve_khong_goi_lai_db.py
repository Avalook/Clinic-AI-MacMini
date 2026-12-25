"""Khách đã check-out rồi mới bỏ / đặt lại dịch vụ ở Việc tồn (25/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_da_ve_khong_goi_lai_db.py

Ba chỗ hở của khu "Dịch vụ đã về còn chờ":

1. Bỏ món cuối làm vòng đọc đủ điều kiện → khách đang ở nhà nằm "Kết quả cần đọc".
   Lượt đã check-out thì không gọi ai; MỞ LẠI lượt thì lúc ấy mới gọi, đúng một chỗ.
2. Nút "Đã làm (quên bấm)" dẫn tới màn phòng không có khách → nút cụt.
3. Món đã có kết quả trông y hệt món chưa ai đụng vào.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

import asyncpg
import pytest

from clinicai.events.catalogue import VONG_DOC
from clinicai.services.checkout_service import CheckoutService
from clinicai.services.hoan_tac_service import HoanTacService
from clinicai.services.luot_kham_service import LuotKhamService
from clinicai.services.so_sua_chi_dinh_service import SoSuaChiDinhService
from clinicai.services.tai_chinh.doc.da_ve_con_cho import da_ve_con_cho
from tests.chay_nguoi_dua_tin import chay_ben_nhan, chay_hanh_trinh
from tests.services.test_check_in_lai_sau_hoan_tac_db import CLINIC, pool  # noqa: F401
from tests.services.test_mo_phong_dong_tien_db import _lam_xong, _thu
from tests.services.test_tai_chinh_kb_dich_vu_db import _ca, _luot
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca, _khoa

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _vong(pool: asyncpg.Pool, visit: str) -> list[str]:  # noqa: F811
    rows = await pool.fetch(
        "SELECT status FROM review_round WHERE visit_id = $1::uuid ORDER BY round_no",
        visit,
    )
    return [str(r["status"]) for r in rows]


async def _cho_doc(pool: asyncpg.Pool, visit: str) -> int:  # noqa: F811
    """Số chỗ "Kết quả cần đọc" còn sống ở hàng bác sĩ."""
    n = await pool.fetchval(
        "SELECT count(*) FROM queue_entry WHERE visit_id = $1::uuid"
        " AND reason = 'REVIEW'"
        " AND status IN ('blocked', 'waiting', 'called', 'serving')",
        visit,
    )
    return int(n)


async def _kham_xong(pool: asyncpg.Pool, ca: Ca, visit: str) -> None:  # noqa: F811
    con = await pool.fetchval(
        "SELECT id::text FROM consultation WHERE visit_id = $1::uuid"
        " AND kind = 'PRIMARY'",
        visit,
    )
    await LuotKhamService(pool).kham_xong(
        consultation_id=con, identity=ca.bac_si, idempotency_key=_khoa()
    )


async def _check_out(pool: asyncpg.Pool, ca: Ca, visit: str) -> None:  # noqa: F811
    await CheckoutService(pool).close(
        identity=ca.le_tan, visit_id=visit, override_reason="Khách cần về gấp"
    )


async def _sa_xong_xn_chua(
    pool: asyncpg.Pool,  # noqa: F811
) -> tuple[Ca, str, dict[str, str]]:
    """Bác sĩ chỉ định siêu âm + xét nghiệm rồi Khám xong; khách trả đủ; siêu âm
    đã làm, xét nghiệm chưa."""
    ca, ma = await _ca(pool, sa=500, xn=300)
    v, o, _so = await _luot(pool, ca, ma, "nghia_vu")
    await _thu(pool, ca, v)
    await chay_hanh_trinh(pool)
    await _kham_xong(pool, ca, v)
    await _lam_xong(pool, ca, o["sa"])
    await chay_ben_nhan(pool, VONG_DOC)
    assert (await _vong(pool, v), await _cho_doc(pool, v)) == (["collecting"], 0)
    return ca, v, o


async def _khong_lam(pool: asyncpg.Pool, ca: Ca, order: str) -> dict[str, Any]:  # noqa: F811
    kq = await HoanTacService(pool).huy_chi_dinh(
        order_id=order, identity=ca.thu_ngan, xac_nhan=True, ly_do="Khách đổi ý"
    )
    await chay_ben_nhan(pool, VONG_DOC)
    return kq


# ── Hở 1: khách đã về không bị gọi lại ─────────────────────────────────────


async def test_bo_mon_cuoi_sau_check_out_khong_goi_khach_da_ve(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    ca, v, o = await _sa_xong_xn_chua(pool)
    await _check_out(pool, ca, v)
    await _khong_lam(pool, ca, o["xn"])
    assert await _cho_doc(pool, v) == 0
    assert await _vong(pool, v) == ["collecting"]


async def test_hoan_tac_sau_check_out_cung_khong_goi(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, v, o = await _sa_xong_xn_chua(pool)
    await _check_out(pool, ca, v)
    kq = await _khong_lam(pool, ca, o["xn"])
    await SoSuaChiDinhService(pool).hoan_tac(
        so_id=kq["so_sua_id"], identity=ca.thu_ngan, ly_do="Bấm nhầm"
    )
    await chay_ben_nhan(pool, VONG_DOC)
    assert await _cho_doc(pool, v) == 0
    dong = (await da_ve_con_cho(pool, ca.thu_ngan))["dong"]
    assert [d["order_id"] for d in dong if d["visit_id"] == v] == [o["xn"]]


async def test_mo_lai_luot_thi_luc_ay_moi_goi_dung_mot_cho(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    ca, v, o = await _sa_xong_xn_chua(pool)
    await _check_out(pool, ca, v)
    await _khong_lam(pool, ca, o["xn"])
    await HoanTacService(pool).mo_lai_luot(visit_id=v, identity=ca.le_tan)
    await chay_ben_nhan(pool, VONG_DOC)
    assert (await _vong(pool, v), await _cho_doc(pool, v)) == (["ready"], 1)


async def test_dang_cho_doc_ma_check_out_roi_mo_lai_van_mot_cho(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    """Khách đã nằm "Kết quả cần đọc" lúc check-out: mở lại không nhân đôi chỗ."""
    ca, v, o = await _sa_xong_xn_chua(pool)
    await _khong_lam(pool, ca, o["xn"])
    assert await _cho_doc(pool, v) == 1
    await _check_out(pool, ca, v)
    assert await _cho_doc(pool, v) == 0
    await HoanTacService(pool).mo_lai_luot(visit_id=v, identity=ca.le_tan)
    await chay_ben_nhan(pool, VONG_DOC)
    assert (await _vong(pool, v), await _cho_doc(pool, v)) == (["ready"], 1)


async def test_chua_check_out_thi_van_goi_nhu_cu(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, v, o = await _sa_xong_xn_chua(pool)
    await _khong_lam(pool, ca, o["xn"])
    assert (await _vong(pool, v), await _cho_doc(pool, v)) == (["ready"], 1)


async def test_bo_mon_duy_nhat_sau_check_out_thi_vong_dong(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    """Vòng rỗng vẫn phải đóng. Giờ "khám xong" không được muộn hơn giờ khách về."""
    ca, ma = await _ca(pool, xn=300)
    v, o, _so = await _luot(pool, ca, ma, "nghia_vu")
    await _thu(pool, ca, v)
    await _kham_xong(pool, ca, v)
    await _check_out(pool, ca, v)
    await pool.execute(
        "UPDATE visit SET closed_at = closed_at - interval '3 hours'"
        " WHERE visit_id = $1::uuid",
        v,
    )
    await _khong_lam(pool, ca, o["xn"])
    assert (await _vong(pool, v), await _cho_doc(pool, v)) == (["closed"], 0)
    assert await pool.fetchval(
        "SELECT exam_completed_at = closed_at FROM visit WHERE visit_id = $1::uuid", v
    )


# ── Hở 2: nút "Đã làm (quên bấm)" chỉ hiện khi phòng còn thấy khách ────────


async def _dong(pool: asyncpg.Pool, ca: Ca, order: str) -> dict[str, Any]:  # noqa: F811
    ds = (await da_ve_con_cho(pool, ca.thu_ngan))["dong"]
    return next(d for d in ds if d["order_id"] == order)


async def _phong_thay(
    pool: asyncpg.Pool,  # noqa: F811
    ca: Ca,
    order: str,
    ngay: str | None = None,
) -> bool:
    """Màn phòng (đúng hàm màn ấy gọi) có hiện món này không."""
    phong = await pool.fetchval(
        "SELECT room_id::text FROM service_order WHERE id = $1::uuid", order
    )
    kq = await LuotKhamService(pool).hang_cho(
        identity=ca.dd, room_id=phong or ca.phong, ngay=ngay
    )
    return order in json.dumps(kq, default=str)


async def _lui_mot_ngay(pool: asyncpg.Pool, visit: str) -> str:  # noqa: F811
    """Lượt của hôm qua (cả chỗ chờ). Trả ngày của lượt."""
    for bang, cot in (
        ("visit", ("created_at", "checked_in_at", "closed_at")),
        ("queue_entry", ("created_at",)),
    ):
        dat = ", ".join(f"{c} = {c} - interval '1 day'" for c in cot)
        await pool.execute(f"UPDATE {bang} SET {dat} WHERE visit_id = $1::uuid", visit)
    return str(
        await pool.fetchval(
            "SELECT (checked_in_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date::text"
            " FROM visit WHERE visit_id = $1::uuid",
            visit,
        )
    )


async def test_vua_check_out_hom_nay_phong_khong_thay_thi_khong_co_nut(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    ca, v, o = await _sa_xong_xn_chua(pool)
    await _check_out(pool, ca, v)
    assert await _phong_thay(pool, ca, o["xn"]) is False
    d = await _dong(pool, ca, o["xn"])
    assert d["phong_href"] is None
    assert "Mở lại" in d["ly_do_khong_bam"]


async def test_khach_hom_qua_da_vao_phong_thi_co_nut_va_bam_duoc(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    ca, v, o = await _sa_xong_xn_chua(pool)
    await _check_out(pool, ca, v)
    ngay = await _lui_mot_ngay(pool, v)
    assert await _phong_thay(pool, ca, o["xn"], ngay) is True
    d = await _dong(pool, ca, o["xn"])
    assert f"ngay={ngay}" in d["phong_href"] and d["ly_do_khong_bam"] is None
    await _lam_xong(pool, ca, o["xn"])  # phòng bấm bù được thật
    ds = (await da_ve_con_cho(pool, ca.thu_ngan))["dong"]
    assert o["xn"] not in {x["order_id"] for x in ds}


async def test_chua_phong_nao_nhan_thi_khong_co_nut(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    ca, ma = await _ca(pool, xn=300)
    v, o, _so = await _luot(pool, ca, ma, "nghia_vu")
    await _thu(pool, ca, v)  # chưa chạy hành trình → chưa phòng nào có khách
    await _check_out(pool, ca, v)
    ngay = await _lui_mot_ngay(pool, v)
    assert await _phong_thay(pool, ca, o["xn"], ngay) is False
    d = await _dong(pool, ca, o["xn"])
    assert d["phong_href"] is None
    assert "Chưa phòng nào nhận" in d["ly_do_khong_bam"]


# ── Hở 3: thấy được món nào đã có kết quả ──────────────────────────────────


async def test_dau_da_co_ket_qua(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, v, o = await _sa_xong_xn_chua(pool)
    await _check_out(pool, ca, v)
    xn = o["xn"]
    assert (await _dong(pool, ca, xn))["dau_ket_qua"] is None

    # Đối tác mới nhận mẫu: KHÔNG phải đã có kết quả.
    await pool.execute(
        "UPDATE service_order SET doi_tac_cho_tai_lieu_luc = now() WHERE id = $1::uuid",
        xn,
    )
    assert (await _dong(pool, ca, xn))["dau_ket_qua"] == "đối tác đã nhận mẫu"

    await pool.execute(
        "UPDATE service_order SET ket_qua_luc = now() WHERE id = $1::uuid", xn
    )
    assert (await _dong(pool, ca, xn))["dau_ket_qua"] == "đã có kết quả"


async def test_lam_ben_ngoai_tep_cho_xac_nhan_chua_phai_ket_qua(
    pool: asyncpg.Pool,  # noqa: F811
) -> None:
    ca, v, o = await _sa_xong_xn_chua(pool)
    await _check_out(pool, ca, v)
    xn = o["xn"]
    await pool.execute(
        "UPDATE service_order SET ket_qua_luc = now(), node_code = ("
        "  SELECT code FROM node_definition WHERE clinic_id = $2::uuid"
        "   AND lam_ben_ngoai ORDER BY code LIMIT 1)"
        " WHERE id = $1::uuid",
        xn,
        CLINIC,
    )
    tep = str(uuid.uuid4())
    await pool.execute(
        "INSERT INTO tep_ket_qua (id, clinic_id, clinic_patient_id, service_order_id,"
        " khoa, loai_tep, mime, so_byte, sha256, tai_len_boi_staff_id,"
        " xac_nhan_trang_thai)"
        " SELECT $1::uuid, o.clinic_id, v.clinic_patient_id, o.id, $3, 'PDF',"
        "        'application/pdf', 10, repeat('a', 64), $4::uuid, 'CHO_XAC_NHAN'"
        "   FROM service_order o JOIN visit v ON v.visit_id = o.visit_id"
        "  WHERE o.id = $2::uuid",
        tep,
        xn,
        f"thu/{tep}.pdf",
        ca.dd.staff_id,
    )
    assert (await _dong(pool, ca, xn))["dau_ket_qua"] is None
    await pool.execute(
        "UPDATE tep_ket_qua SET xac_nhan_trang_thai = 'HOP_LE',"
        " xac_nhan_luc = now(), xac_nhan_boi_staff_id = $2::uuid WHERE id = $1::uuid",
        tep,
        ca.bac_si.staff_id,
    )
    assert (await _dong(pool, ca, xn))["dau_ket_qua"] == "đã có kết quả"


# ── Hai người bấm cùng lúc ─────────────────────────────────────────────────


async def test_hai_nguoi_cung_bam_khach_khong_lam(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Lượt bị khoá (``khoa_luot`` FOR UPDATE) nên người sau thấy món đã bỏ. Kiểm
    KẾT QUẢ: một lần bỏ, tiền thừa ghi một lần."""
    ca, v, o = await _sa_xong_xn_chua(pool)
    await _check_out(pool, ca, v)
    kq = await asyncio.gather(
        *(
            HoanTacService(pool).huy_chi_dinh(
                order_id=o["xn"], identity=ai, xac_nhan=True, ly_do="Khách đổi ý"
            )
            for ai in (ca.thu_ngan, ca.bac_si)
        )
    )
    assert sorted(bool(k.get("already")) for k in kq) == [False, True]
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM so_sua_chi_dinh WHERE service_order_id = $1::uuid"
            " AND hanh_dong = 'BO'",
            o["xn"],
        )
        == 1
    )
