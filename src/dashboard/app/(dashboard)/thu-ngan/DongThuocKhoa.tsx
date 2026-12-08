"use client";

// DÒNG THUỐC KHOÁ VÌ HẾT HÀNG (Tuyền 30/11). Máy chủ quyết (`thuoc.hoa_don_thuoc`):
// dòng có `khoa` + `ly_do_khoa`, `thanh_tien = null`, không cộng vào `tong`; các dòng
// khác thu bình thường. Màn chỉ vẽ: dòng xám, lý do ngay dưới tên, không có tiền.
// Lý do do máy chủ viết — "Hết ở quầy và kho — không thu", "Quầy hết — kho còn N,
// chuyển kho → quầy rồi thu" (08/12), "Chỉ còn N … — sửa số lượng còn N để thu",
// hoặc câu thiếu hệ số đơn vị — màn không tự viết lại.
// Hàm thuần (đọc cờ, test chạy được) ở `lib/dong-thuoc-khoa.ts`.

import type { DongCoKhoa } from "@/lib/dong-thuoc-khoa";

/** Một dòng trong khối thu (`NhomThu`): dòng khoá xám, lý do dưới tên, không có tiền. */
export function DongHoaDonThu({ d, tien }: { d: DongCoKhoa; tien: (n: number) => string }) {
  if (d.khoa) {
    return (
      <li className="rounded-control bg-surface-muted px-2 py-1 text-ink-faint">
        <span className="text-body">
          {d.ten}
          <span>
            {" "}
            × {d.so_luong.toLocaleString("vi-VN")}
            {d.don_vi ? ` ${d.don_vi}` : ""}
          </span>
        </span>
        <span role="status" className="block text-meta text-ink-muted">
          {d.ly_do_khoa}
        </span>
      </li>
    );
  }
  return (
    <li className="flex flex-wrap items-baseline justify-between gap-x-3">
      <span className="min-w-0 text-body text-ink">
        {d.ten}
        {d.so_luong !== 1 || d.don_vi ? (
          <span className="text-ink-muted">
            {" "}
            × {d.so_luong.toLocaleString("vi-VN")}
            {d.don_vi ? ` ${d.don_vi}` : ""}
            {d.don_gia !== null ? ` × ${tien(d.don_gia)}` : ""}
          </span>
        ) : null}
        {d.ben_thu === "EXTERNAL_PARTNER" ? (
          <span className="text-meta text-ink-muted"> · đối tác tự thu, không cộng</span>
        ) : null}
      </span>
      <span
        className={d.van_de ? "w-full text-meta text-warning" : "shrink-0 text-body tabular-nums text-ink"}
      >
        {d.van_de ?? (d.thanh_tien !== null ? tien(d.thanh_tien) : "—")}
      </span>
    </li>
  );
}

/** Mọi dòng đều khoá: nút thu đã vô hiệu (máy chủ `thu_duoc = false`) — nói vì sao. */
export function CauMoiDongKhoa({ dong }: { dong: DongCoKhoa[] }) {
  if (dong.length === 0 || !dong.every((d) => d.khoa)) return null;
  return (
    <p role="status" className="text-meta text-warning">
      Mọi thuốc trong đơn đều hết hàng — không có khoản nào để thu.
    </p>
  );
}

/** Lý do khoá ngay dưới tên thuốc ở ô "Khách lấy thuốc nào?". */
export function LyDoKhoaDong({ lyDo }: { lyDo: string | undefined }) {
  if (!lyDo) return null;
  return (
    <p role="status" className="pl-6 text-meta font-semibold text-ink-muted">
      {lyDo}
    </p>
  );
}
