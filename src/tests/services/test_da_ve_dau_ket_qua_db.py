"""Khu "Dịch vụ đã về còn chờ": dấu "đã có kết quả" cạnh tên dịch vụ (25/12/2026).

    scripts/test-nhanh.sh src/tests/services/test_da_ve_dau_ket_qua_db.py

Người bấm "Khách không làm" đẩy tiền vào ví khách, nên phải biết món ấy đã có kết quả
(tệp, phiếu đã Hoàn tất) hoặc mẫu đã ở chỗ đối tác. Hai chỗ hở còn lại của khu này ở
``test_da_ve_khong_goi_lai_db.py``.
"""

from __future__ import annotations

import uuid

import asyncpg
import pytest

from clinicai.phieu_kham.mau_goi_y import MAU_CHUNG
from clinicai.services.form_engine_service import FormEngineService
from clinicai.services.hoan_tac_service import HoanTacService
from tests.services.test_check_in_lai_sau_hoan_tac_db import CLINIC, pool  # noqa: F401
from tests.services.test_da_ve_khong_goi_lai_db import (
    _check_out,
    _dong,
    _sa_xong_xn_chua,
)
from tests.services.test_thu_tien_xep_phong_mang_sang_db import Ca

pytestmark = [pytest.mark.db, pytest.mark.asyncio]


async def _dien_phieu(
    pool: asyncpg.Pool,  # noqa: F811
    ca: Ca,
    order: str,
    *,
    hoan_tat: bool,
) -> None:
    """Điền phiếu kết quả bằng đúng lệnh màn gọi; ``hoan_tat`` = bấm Hoàn tất."""
    fe = FormEngineService(pool)
    p = await fe.mo_phieu(
        service_order_id=order, form_id=f"KQ_{MAU_CHUNG}", identity=ca.dd
    )
    luu = await fe.luu_nhap(
        phieu_id=p["id"],
        du_lieu={"noi_dung": {"gia_tri": "Bình thường", "nguon": "USER"}},
        expected_revision=p["revision"],
        identity=ca.dd,
    )
    if hoan_tat:
        await fe.hoan_tat(
            phieu_id=p["id"], expected_revision=luu["revision"], identity=ca.dd
        )


async def test_phieu_da_hoan_tat_la_da_co_ket_qua(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Hoàn tất phiếu KHÔNG ghi ``ket_qua_luc``. Phòng hoàn tác Xong rồi khách về: món
    trở lại danh sách, phiếu vẫn còn đó, dấu phải nói ra."""
    ca, v, o = await _sa_xong_xn_chua(pool)
    await _dien_phieu(pool, ca, o["xn"], hoan_tat=True)
    await HoanTacService(pool).hoan_tac_xong_dich_vu(
        order_id=o["xn"], identity=ca.dd, ly_do="Bấm nhầm", xac_nhan=True
    )
    await _check_out(pool, ca, v)
    assert await pool.fetchval(
        "SELECT ket_qua_luc IS NULL FROM service_order WHERE id = $1::uuid", o["xn"]
    )
    assert (await _dong(pool, ca, o["xn"]))["dau_ket_qua"] == "đã có kết quả"


async def test_phieu_lay_mau_gui_di_chua_phai_ket_qua(pool: asyncpg.Pool) -> None:  # noqa: F811
    """Dịch vụ khai "kết quả về sau" (LATER): Hoàn tất phiếu mới là lấy mẫu xong."""
    ca, v, o = await _sa_xong_xn_chua(pool)
    await pool.execute(
        "INSERT INTO dich_vu_mau_ket_qua"
        " (clinic_id, service_code, mau, result_mode, gan_boi)"
        " SELECT clinic_id, service_code, $2, 'LATER', $3::uuid"
        "   FROM service_order WHERE id = $1::uuid",
        o["xn"],
        MAU_CHUNG,
        ca.bac_si.staff_id,
    )
    await _dien_phieu(pool, ca, o["xn"], hoan_tat=True)
    await HoanTacService(pool).hoan_tac_xong_dich_vu(
        order_id=o["xn"], identity=ca.dd, ly_do="Bấm nhầm", xac_nhan=True
    )
    await pool.execute(
        "UPDATE service_order SET doi_tac_cho_tai_lieu_luc = now() WHERE id = $1::uuid",
        o["xn"],
    )
    await _check_out(pool, ca, v)
    assert (await _dong(pool, ca, o["xn"]))["dau_ket_qua"] == "đối tác đã nhận mẫu"


async def test_phieu_con_nhap_chua_phai_ket_qua(pool: asyncpg.Pool) -> None:  # noqa: F811
    ca, v, o = await _sa_xong_xn_chua(pool)
    await _dien_phieu(pool, ca, o["xn"], hoan_tat=False)
    await _check_out(pool, ca, v)
    assert (await _dong(pool, ca, o["xn"]))["dau_ket_qua"] is None


async def test_doi_tac_nhan_mau_roi_moi_co_ket_qua(pool: asyncpg.Pool) -> None:  # noqa: F811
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
