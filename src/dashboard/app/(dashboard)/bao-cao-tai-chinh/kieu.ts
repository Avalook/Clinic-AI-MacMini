// Khuôn dữ liệu của `GET /api/v1/tai-chinh/bao-cao*` (router `tai_chinh_bao_cao.py`)
// và hàm đọc. Mọi con số do máy chủ tính — ở đây chỉ có tên hiển thị.

import { useEffect, useState } from "react";

export type OTien = { thu: number; huy: number; hoan: number; thuc_thu: number };
export type ODoanhThu = { gop: number; giam_tru: number; thuan: number };
export type SoDu = { vi: number; nhan_truoc: number; cho_hoan: number; khach_no: number; no_da_xoa: number };
export type DichVu = ODoanhThu & { khoa: string; nhom: string; ten: string; so_lan: number; so_lan_dao: number };
export type Khach = { khach_id: string | null; ten_khach: string | null; ma_khach: string | null };
/** Giá gốc − giảm giá − trả lại = thuần. */
export type OGiaGoc = { gia_goc: number; giam_gia: number; tra_lai: number; thuan: number };
export type KhoiThuNgan = "thu" | "ra" | "thuc_thu";
export type OThuNgan = Record<KhoiThuNgan, { so_tien: number; so_luong: number }>;
/** `o` và `tong` cùng thứ tự với `cot`; cột có `hinh_thuc` rỗng là cột Tổng. */
export type BangNguoiThu = {
  loai: string; ten: string; don_vi: string;
  cot: { hinh_thuc: string | null; tai_khoan: string | null; ten: string }[];
  dong: { nguoi_id: string | null; ten: string; vi_tri: string[]; o: OThuNgan[] }[];
  tong: OThuNgan[];
};
export type TinhTrangSo = "KHOP" | "LECH" | "CHUA_DU" | "DANG_CHO";
export type BaoCao = {
  tu: string; den: string;
  gia_goc: { theo_nhom: Record<string, OGiaGoc>; tong: OGiaGoc };
  theo_thu_ngan: BangNguoiThu[];
  /** Phần tiền vào là khách trả nợ của lượt đã về. */
  no_thu_duoc: number;
  /** Giờ bật sổ — chỉ có khi kỳ đang xem gồm phần trước giờ đó. */
  so_tu: string | null;
  dong_tien: OTien;
  doanh_thu: { theo_nhom: Record<string, ODoanhThu>; tong: ODoanhThu };
  nghia_vu: { dau: SoDu; cuoi: SoDu };
  can: {
    khop: boolean; tinh_trang: TinhTrangSo;
    /** Việc đã xảy ra mà chưa có trong sổ: số trên báo cáo đang thiếu. */
    chua_vao_so: { dang_cho: number; hong: number; luot_dau_ky_hong: number };
    tong_lech: number; so_khach_lech: number; khach_lech: (Khach & { lech: number })[];
  };
  theo_dich_vu: DichVu[]; khop_dich_vu: boolean;
  theo_hinh_thuc: (OTien & { ma: string; ten: string })[];
  theo_tai_khoan: (OTien & { id: string | null; ten: string })[];
};

/** `tong`, `so_dong` tính đủ; `bi_cat` = danh sách chỉ hiện phần đầu. */
export type DanhSach<T> = { tong: number; so_dong: number; bi_cat: boolean; dong: T[] };
export type DongChot = Khach & {
  id: string; luc: string; ten: string | null; visit_id: string; so_tien: number | null; tinh_trang: string;
};
export type KhoiChot = DanhSach<DongChot> & { so_chua_gia: number };
export type DaChot = { chot_moi: KhoiChot; chua_lam: KhoiChot };
export type DongDoanhThu = Khach & {
  luc: string; loai: string; nhan: string; dich_vu: string; so_tien: number; su_kien: string | null; visit_id: string;
};
export type KhachNghiaVu = Khach & {
  so_tien: number; luc: string;
  cac_phan: { nguon: string; visit_id: string | null; luc: string; su_kien: string | null; so_tien: number }[];
};
export type DongTien = Khach & {
  luc: string; loai: string; nhan: string; so_tien: number; hinh_thuc: string; tai_khoan: string | null;
  /** `phieu_hoan_id` chỉ có ở khoản hoàn; `phieu_id` khi ấy là phiếu thu gốc. */
  phieu_id: string; phieu_hoan_id: string | null; visit_id: string | null;
};

/** Thứ đang mở trong hộp truy ngược. */
export type Mo =
  | { loai: "dich_vu"; tieuDe: string; khoa: string }
  | { loai: "nghia_vu"; tieuDe: string; o: keyof SoDu; moc: "dau" | "cuoi" }
  | { loai: "doanh_thu"; tieuDe: string; o: keyof OGiaGoc; nhom?: string }
  /** `kind` dich_vu | thuoc; `nguoi` rỗng = không rõ người thu. */
  | { loai: "tien"; tieuDe: string; o: keyof OTien | KhoiThuNgan; hinhThuc?: string; taiKhoan?: string; kind?: string; nguoi?: string }
  /** Danh sách khách trả nợ của Báo cáo cuối ngày. */
  | { loai: "tra_no"; tieuDe: string; url: string }
  | { loai: "chot"; tieuDe: string; khoi: KhoiChot };

export const TEN_NHOM: Record<string, string> = {
  KHAM: "Khám", DICH_VU: "Dịch vụ", LIEU_TRINH: "Liệu trình", THUOC: "Thuốc", VAT_TU: "Vật tư",
};

/** Đọc một cửa JSON. Kết quả gắn với `url` đã hỏi: đổi kỳ thì số cũ tự biến mất, không
 *  bao giờ hiện số của kỳ trước dưới ngày mới. */
export function useDoc<T>(url: string): { data: T | null; loi: string | null; dangTai: boolean } {
  const [kq, setKq] = useState<{ url: string; data: T | null; loi: string | null } | null>(null);
  useEffect(() => {
    const huy = new AbortController();
    void (async () => {
      let data: T | null = null;
      let loi: string | null = null;
      try {
        const r = await fetch(url, { cache: "no-store", signal: huy.signal });
        const d = await r.json();
        if (r.ok) data = d as T;
        else loi = typeof d.error === "string" ? d.error : "Không đọc được số liệu.";
      } catch {
        loi = "Mất kết nối tới máy chủ.";
      }
      if (!huy.signal.aborted) setKq({ url, data, loi });
    })();
    return () => huy.abort();
  }, [url]);
  const dung = kq?.url === url ? kq : null;
  return { data: dung?.data ?? null, loi: dung?.loi ?? null, dangTai: dung === null };
}
