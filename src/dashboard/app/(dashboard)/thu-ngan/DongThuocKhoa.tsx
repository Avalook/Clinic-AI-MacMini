"use client";

// DÒNG THUỐC KHOÁ VÌ HẾT HÀNG (Tuyền 30/11). Máy chủ quyết (`thuoc.hoa_don_thuoc`):
// dòng có `khoa` + `ly_do_khoa`, `thanh_tien = null`, không cộng vào `tong`; các dòng
// khác thu bình thường. Màn chỉ vẽ: dòng xám, lý do ngay dưới tên, không có tiền.
// Lý do có ba dạng — "Hết ở quầy và kho — không thu", "Chỉ còn N … — sửa số lượng còn
// N để thu", hoặc câu thiếu hệ số đơn vị — chữ của máy chủ, màn không tự viết lại.

/** Phần của một dòng hoá đơn mà khối này cần đọc. */
export interface DongCoKhoa {
  source_id: string;
  ten: string;
  so_luong: number;
  don_vi: string | null;
  don_gia: number | null;
  thanh_tien: number | null;
  ben_thu: "CLINIC" | "EXTERNAL_PARTNER";
  van_de: string | null;
  /** Máy chủ: dòng thuốc chưa thu mà quầy + kho không đủ — không thu được. */
  khoa?: boolean;
  ly_do_khoa?: string | null;
}

/** {id dòng đơn: lý do khoá} — cho ô "Khách lấy thuốc nào?" (`ChinhDonQuay`). */
export function lyDoKhoaTheoDong(dong: DongCoKhoa[] | undefined): Record<string, string> {
  const ra: Record<string, string> = {};
  for (const d of dong ?? []) if (d.khoa && d.ly_do_khoa) ra[d.source_id] = d.ly_do_khoa;
  return ra;
}

/**
 * Ô số lượng của dòng khoá có khoá theo không? Dòng "Chỉ còn N": sửa số còn N là cách
 * mở khoá → ô số MỞ. Kho của cơ sở hết hẳn thuốc này (`con_hang` máy chủ trả cho ô kê)
 * thì sửa số không mở được → khoá ô số. Không thấy thuốc trong danh mục: để mở (sửa số
 * vô hại, máy chủ vẫn khoá dòng).
 */
export function khoaOSo(
  lyDo: string | undefined,
  mauThuoc: { drug_catalog_id: string | null; con_hang?: boolean }[],
  thuoc: string | null,
): boolean {
  if (!lyDo || !thuoc) return false;
  return mauThuoc.find((m) => m.drug_catalog_id === thuoc)?.con_hang === false;
}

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
