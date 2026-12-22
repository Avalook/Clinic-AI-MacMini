"use client";

// Dòng riêng ở tab "Đã thanh toán hôm nay": tiền hoàn chi hôm nay cho phiếu thu từ
// ngày trước (22/12/2026). Máy chủ đã trừ vào ô thực thu; ở đây chỉ kể từng khoản
// để người đứng quầy giải thích được vì sao két ít hơn tổng các phiếu bên dưới.

import { tenHinhThuc } from "@/lib/hinh-thuc-thu";

export interface KhoanHoanTruoc {
  refund_id: string;
  ten: string | null;
  ma_bn: string | null;
  so_tien: number;
  hinh_thuc: string | null;
  luc: string;
  thu_luc: string;
}

const NGAY = { timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit" } as const;
const GIO = { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit" } as const;

export default function HoanPhieuTruoc({ ds }: { ds: KhoanHoanTruoc[] }) {
  if (ds.length === 0) return null;
  const tong = ds.reduce((t, k) => t + k.so_tien, 0);
  return (
    <div className="rounded-card border border-line bg-surface p-3 text-sm text-ink-soft">
      <p>
        Hoàn cho phiếu ngày trước (đã trừ vào thực thu):{" "}
        <b className="text-ink">−{tong.toLocaleString("vi-VN")} đ</b>
      </p>
      <ul className="mt-1 grid gap-1 text-xs">
        {ds.map((k) => (
          <li key={k.refund_id}>
            {k.ten ?? "—"} {k.ma_bn ?? ""} · −{k.so_tien.toLocaleString("vi-VN")} đ
            {k.hinh_thuc ? ` ${tenHinhThuc(k.hinh_thuc).toLowerCase()}` : ""} lúc{" "}
            {new Date(k.luc).toLocaleTimeString("vi-VN", GIO)} · phiếu thu ngày{" "}
            {new Date(k.thu_luc).toLocaleDateString("vi-VN", NGAY)}
          </li>
        ))}
      </ul>
    </div>
  );
}
