"""Sổ kho cộng theo HÀNG LÔ trong một khoảng — MỘT nơi trả lời "tồn đầu / nhập / xuất /
… / tồn cuối" cho mọi báo cáo kho (luật 1): "Báo cáo tổng hợp"
(`thuoc/bao_cao_tong_hop.py`) và hàm đối chứng `kho_thuoc_service.xuat_nhap_ton`
(chỉ test gọi) cùng ghép CTE này.

Tham số SQL cố định: `$1` clinic_id · `$2` 00:00 VN ngày đầu · `$3` 00:00 VN ngày SAU
ngày cuối · `$4` loại sổ VẬT LÝ (`kho_thuoc_service.LOAI_VAT_LY`). Tồn đầu / cuối của
một hàng lô = `quantity_on_hand − tu_dau` / `− tu_cuoi` (tính NGƯỢC từ tồn hiện tại).

Mọi cột phát sinh chỉ tính dòng TRONG khoảng (`performed_at < $3`). Số ròng:
`xuat` = giao − hoàn tác giao; `chuyen` = vào − ra của hàng ấy (KHO ↔ QUẦY).
"""

from __future__ import annotations

#: CTE `so` (không có chữ WITH) — ghép: ``f"WITH {SO_THEO_LO}, lo AS (...)"``.
SO_THEO_LO = """
so AS (
    SELECT t.drug_batch_id,
           sum(t.quantity) AS tu_dau,
           sum(t.quantity) FILTER (WHERE t.performed_at >= $3) AS tu_cuoi,
           sum(t.quantity) FILTER (WHERE t.performed_at < $3
               AND t.txn_type = 'RECEIVE') AS nhap,
           sum(-t.quantity) FILTER (WHERE t.performed_at < $3
               AND t.txn_type IN ('DISPENSE', 'DISPENSE_REVERSAL')) AS xuat,
           sum(t.quantity) FILTER (WHERE t.performed_at < $3
               AND t.txn_type IN ('CHUYEN_RA', 'CHUYEN_VAO')) AS chuyen,
           sum(t.quantity) FILTER (WHERE t.performed_at < $3
               AND t.txn_type = 'ADJUST') AS dieu_chinh,
           sum(-t.quantity) FILTER (WHERE t.performed_at < $3
               AND t.txn_type = 'DISCARD') AS huy,
           sum(t.quantity) FILTER (WHERE t.performed_at < $3
               AND t.txn_type = 'RETURN_RECEIVED') AS tra_lai
      FROM public.inventory_txn t
     WHERE t.clinic_id = $1::uuid
       AND t.performed_at >= $2
       AND t.txn_type = ANY($4::text[])
     GROUP BY t.drug_batch_id
)"""
