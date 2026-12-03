"""Bước chuẩn bị "khách trả thuốc" cho test (không phải tệp test).

Đường cũ (`PharmacyService.khach_tra_thuoc` + hàng chờ kiểm) đã xoá 03/12/2026; đường
mới là `khach_tra_thuoc.ghi.ghi_phieu_hoan` (một phiếu HOAN, thuốc bán lại được NGAY).
Test nào chỉ cần "có một lần khách trả" để kiểm luật khác thì gọi hàm này.
"""

from __future__ import annotations

import re
import uuid
from decimal import Decimal
from typing import Any

import asyncpg

from clinicai.api.identity import StaffIdentity
from clinicai.services.khach_tra_thuoc.ghi import ghi_phieu_hoan

_DINH_NGHIA_HAM = (
    "SELECT p.oid::regprocedure::text, pg_get_functiondef(p.oid) FROM pg_proc p"
    " JOIN pg_namespace n ON n.oid = p.pronamespace"
    " WHERE n.nspname = 'public' AND p.prokind IN ('f', 'p')"
)


async def chay_lai_giu_ham_moi(pool: asyncpg.Pool, sql: str) -> None:
    """Chạy lại một migration CŨ rồi trả mọi hàm nó viết đè về bản hiện hành.

    Migration cũ còn định nghĩa bản cũ của hàm mà migration sau đã thay (vd
    `gac_ban_tu_quay`, thay ở 20261101400000). Để nguyên thì DB của worker xdist
    mang hàm cũ cho mọi bài chạy sau: test_ghep_don_vi_hoan_tac_db đỏ "Lô này
    đang ở KHO" ở lượt CI nào xếp nó sau bài này (09–13/11).
    """
    truoc = {r[0]: r[1] for r in await pool.fetch(_DINH_NGHIA_HAM)}
    # Ràng buộc `phieu_kho_chuyen_du_bo` bản cũ không biết loại HOAN (03/12): DB worker
    # đã có phiếu HOAN của bài khác thì ADD bản cũ đỏ, và bản cũ để lại sẽ làm các bài
    # sau không ghi được phiếu HOAN → thêm NOT VALID, xong trả về bản hiện hành.
    rang_buoc = await pool.fetchval(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
        " WHERE conname = 'phieu_kho_chuyen_du_bo'"
        " AND conrelid = 'public.phieu_kho'::regclass"
    )
    sql = re.sub(
        r"(ADD CONSTRAINT phieu_kho_chuyen_du_bo CHECK \(.*?END\))",
        r"\1 NOT VALID",
        sql,
        flags=re.DOTALL,
    )
    try:
        await pool.execute(sql)
    finally:
        sau = {r[0]: r[1] for r in await pool.fetch(_DINH_NGHIA_HAM)}
        for ten, dinh_nghia in truoc.items():
            if sau.get(ten) != dinh_nghia:
                await pool.execute(dinh_nghia)
        if rang_buoc:
            await pool.execute(
                "ALTER TABLE public.phieu_kho DROP CONSTRAINT IF EXISTS"
                " phieu_kho_chuyen_du_bo;"
                f" ALTER TABLE public.phieu_kho ADD CONSTRAINT phieu_kho_chuyen_du_bo"
                f" {rang_buoc}"
            )


async def khach_cua_lan_giao(pool: asyncpg.Pool, dispense_txn_id: str) -> str:
    """`clinic_patient_id` của đơn mà lần giao này thuộc về."""
    kh = await pool.fetchval(
        "SELECT p.clinic_patient_id::text FROM inventory_txn t"
        " JOIN prescription p ON p.id = t.ref_id AND p.clinic_id = t.clinic_id"
        " WHERE t.id = $1::uuid",
        dispense_txn_id,
    )
    assert kh, "lần giao không có khách"
    return str(kh)


async def tra_thuoc(
    pool: asyncpg.Pool,
    identity: StaffIdentity,
    dispense_txn_id: str,
    so_luong: Decimal | float | int | str = 1,
    *,
    noi_ve: str | None = None,
    khoa_gui: str | None = None,
) -> dict[str, Any]:
    """Ghi một phiếu khách trả một dòng (khoá gửi mới nếu không truyền)."""
    return await ghi_phieu_hoan(
        pool,
        identity=identity,
        khoa_gui=khoa_gui or str(uuid.uuid4()),
        clinic_patient_id=await khach_cua_lan_giao(pool, dispense_txn_id),
        noi_ve=noi_ve,
        dong=[{"dispense_txn_id": dispense_txn_id, "so_luong": so_luong}],
    )
