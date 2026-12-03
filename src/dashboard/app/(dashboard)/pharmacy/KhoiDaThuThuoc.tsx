// Khối "ĐÃ THU" tiền thuốc ở Cấp thuốc (Tuyền 03/12/2026: chữ "Đã thu" quá bé,
// không thấy tổng tiền, không có nút in, không nối sang thu ngân thuốc).
//
// Số tiền, lúc thu, hình thức do máy chủ trả (`da_thu_chi_tiet` của
// `GET /pharmacy/ban-le/{visit}`) — ở đây chỉ vẽ. In = hoá đơn thuốc 80mm của lượt
// (cùng bản CSKH in, `/print/hoa-don-thuoc`); phiếu nằm ở "Lịch sử thu thuốc".

import Link from "next/link";
import type { ReactNode } from "react";

import { buttonClass } from "@/components/ui/Button";
import NutInPhieu from "@/components/ui/NutInPhieu";
import { nhanPhan, tenHinhThuc, tien } from "@/lib/hinh-thuc-thu";
import type { PhanThu } from "@/lib/hinh-thuc-thu";

export interface DaThuChiTiet {
  so_tien: number;
  luc: string;
  phan: PhanThu[];
  phuong_thuc: string | null;
}

const gio = (iso: string) =>
  new Date(iso).toLocaleString("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh",
    hour: "2-digit",
    minute: "2-digit",
    day: "2-digit",
    month: "2-digit",
  });

export default function KhoiDaThuThuoc({
  tieuDe,
  visitId,
  ct,
  hoanTac,
}: {
  tieuDe: string;
  visitId: string;
  ct: DaThuChiTiet;
  /** Nút "Hoàn tác lần thu" (lượt bán lẻ) — cha quyết có hay không. */
  hoanTac?: ReactNode;
}) {
  return (
    <div className="border-b border-line px-4 py-3 last:border-b-0">
      <p className="text-meta font-semibold uppercase tracking-wide text-ink-muted">{tieuDe}</p>
      <div className="mt-2 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-title font-semibold text-success">
            Đã thu <span className="tabular-nums">{tien(ct.so_tien)}</span>
          </p>
          <p className="text-meta text-ink-muted">
            {nhanPhan(ct.phan) || tenHinhThuc(ct.phuong_thuc)} · lúc {gio(ct.luc)}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <NutInPhieu href={`/print/hoa-don-thuoc/${visitId}`} size="lg">
            In hoá đơn thuốc
          </NutInPhieu>
          <Link href="/thu-ngan/thuoc/lich-su" className={buttonClass("secondary", "lg")}>
            Xem ở Thu ngân thuốc
          </Link>
        </div>
      </div>
      {hoanTac ? <div className="mt-3 border-t border-line pt-3">{hoanTac}</div> : null}
    </div>
  );
}
