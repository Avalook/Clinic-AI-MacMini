// Cách dùng có cấu trúc (PR E, 26/11/2026) — HÌNH dữ liệu mặc định ở Danh mục + chữ
// hiển thị. Câu in do máy chủ sinh: `src/clinicai/services/thuoc/cach_dung.py`.

export type KieuDung = "ngay" | "tuan" | "thang" | "cach_ngay" | "chu_ky" | "chu";

/** Cùng hình `CachDung` ở máy chủ. Số có thể về dạng chuỗi ("0.5") — đọc bằng `so`. */
export interface CachDungCT {
  kieu: KieuDung;
  moi_lan?: number | string | null;
  khoang_lan?: [number | string, number | string] | null;
  so_lan?: number | null;
  khoang_so_lan?: [number, number] | null;
  tu_ngay?: number | null;
  den_ngay?: number | null;
  trong_ngay?: number | null;
  don_vi_lieu?: string;
  thoi_diem?: string;
}

export const NHAN_KIEU: [KieuDung, string][] = [
  ["ngay", "Mỗi ngày"],
  ["tuan", "Mỗi tuần"],
  ["cach_ngay", "Cách ngày"],
  ["chu_ky", "Theo chu kỳ kinh"],
  ["chu", "Chỉ ghi chữ"],
];

/** "0.5" / 0.5 / null → số hoặc null. */
export function so(x: number | string | null | undefined): number | null {
  if (x == null || x === "") return null;
  const n = Number(String(x).replace(",", "."));
  return Number.isFinite(n) ? n : null;
}
