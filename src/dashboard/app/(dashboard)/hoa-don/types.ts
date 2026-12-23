import type { ReportAccess } from "../reports/access";

export interface DongHoaDon {
  id: string; ten: string; so_luong: number; thanh_tien: number; da_bo: boolean;
  thanh_tien_truoc_giam?: number; giam_gia?: number;
  /** Phòng làm dịch vụ — máy chủ viết sẵn như phiếu thu in ("Phòng X · BS Y"). */
  phong?: string | null;
}
export interface PhieuHoan {
  id: string; ma: string; so_tien: number; trang_thai: string; hinh_thuc?: string | null;
  /** Hoàn chuyển khoản từ tài khoản nào (31/10/2026). */
  ten_tai_khoan?: string | null;
  lap_luc: string | null; hoan_luc: string | null;
  nguoi_lap: string | null; nguoi_hoan: string | null; ly_do: string | null;
  huy_luc?: string | null; nguoi_huy?: string | null; ly_do_huy?: string | null;
  dong: DongHoaDon[];
}
/** Một việc làm tiền của phiếu thay đổi SAU khi bấm thu (máy chủ tính). */
export interface SuKien {
  luc: string | null;
  loai: "DOI_HINH_THUC" | "BO_DICH_VU" | "HOAN_TIEN" | "HUY_PHIEU" | "HUY_CHO_CK";
  nguoi: string | null; mo_ta: string; ly_do: string | null; so_tien: number;
  trang_thai?: string; sau_giay?: number | null;
}
/** Việc còn tồn của mọi ngày — quầy / CSKH xử lý bằng nút có sẵn thì tự hết. */
export interface ViecTon {
  loai: string; ten_loai: string; luc: string | null;
  patient_id: string | null; ten: string | null; ma_bn: string | null;
  so_tien: number; ma: string | null; visit_id: string | null; kind: string | null;
  mo_ta: string | null; nguoi: string | null;
  /** Ngày THẬT của lượt (đóng, không thì tạo) — `luc` có thể là giờ dòng sổ. */
  luot_ngay?: string | null; luot_con_mo?: boolean;
  /** Nhóm do máy chủ gắn: khách nợ phòng khám / phòng khám nợ khách. */
  nhom_no?: "no_khach" | "no_phong_kham" | null;
  /** Đích nút "Xử lý" — máy chủ quyết; `lego` chỉ để ẩn nút khi thiếu quyền. */
  xu_ly?: { href?: string; nhan?: string; lego?: string; huong_dan?: string } | null;
}
export interface PhieuThu {
  id: string; ma: string; visit_id: string; kind: string; trang_thai: string;
  thu_trong_ky?: boolean; can_doi_soat?: boolean;
  /** Mã vì sao cần đối soát + số ngân hàng báo nhận lúc xác minh CK (G4d, R1). */
  doi_soat_ly_do?: string[]; so_tien_thuc_nhan?: number | null;
  so_tien: number; da_hoan: number; cho_hoan: number; thu_rong: number;
  /** Trả trộn còn chờ chuyển khoản: `da_thu` = phần đã nhận, `cho_ck` = phần chờ về. */
  da_thu?: number; cho_ck?: number;
  tong_truoc_giam: number; giam_gia: number; kieu_giam: "AMOUNT" | "PERCENT" | null;
  gia_tri_giam: number | null; ly_do_giam: string | null; nguoi_giam: string | null; giam_luc: string | null;
  hinh_thuc: string; lap_luc: string | null; thu_luc: string | null; huy_luc: string | null;
  /** Chữ máy chủ dựng: một hình thức, hoặc "Tiền mặt 300.000đ + Chuyển khoản 1.450.000đ". */
  nhan_hinh_thuc?: string;
  /** Có khi đang lọc một hình thức: số trên phiếu chỉ là phần đó, đây là tổng cả phiếu. */
  phan_ca_phieu?: { so_tien: number };
  /** Phần chuyển khoản + tài khoản nhận (31/10/2026); tên null = chưa phân loại. */
  chuyen_khoan?: number; tai_khoan_id?: string | null; ten_tai_khoan?: string | null;
  nguoi_lap: string | null; nguoi_thu: string | null; nguoi_huy: string | null;
  ly_do_huy: string | null; dong: DongHoaDon[]; hoan: PhieuHoan[];
  su_kien?: SuKien[];
  /** Lý do phiếu lệch đường chuẩn (rỗng = phiếu đúng) — máy chủ tính. */
  lech?: string[]; ten_lech?: string[];
}
export interface KhachHoaDon {
  id: string; ten: string; ma_bn: string | null; so_dien_thoai: string | null;
  da_thu: number; da_hoan: number; cho_hoan: number; thu_rong: number;
  tong_truoc_giam: number; giam_gia: number;
  da_thu_dich_vu?: number; da_thu_thuoc?: number; chua_tra_lai?: number;
  /** Từng khoản "chưa trả lại" — máy chủ gom; `luot_ngay` = ngày (VN) của lượt giữ khoản. */
  tien_thua?: { ten: string; so_tien: number; loai: string; ly_do?: string | null; visit_id: string; luot_ngay?: string | null }[];
  viec_ton?: ViecTon[]; co_phieu_huy?: boolean;
  so_phieu: number; trang_thai: string; phieu: PhieuThu[];
  can_doi_soat?: boolean; canh_bao?: string[];
}
export interface DanhSachData {
  tu: string; den: string; access: ReportAccess;
  /** Cơ sở đã ngừng hoạt động — không tính vào Việc còn tồn khi không chọn cơ sở (rỗng khi đã chọn cơ sở). */
  co_so_ngung?: { id: string; ten: string }[];
  tong: {
    tong_truoc_giam: number; giam_gia: number; da_thu: number; da_hoan: number; cho_hoan: number;
    thu_rong: number; so_phieu: number; so_khach: number;
    chua_tra_lai?: number; so_viec_ton?: number; gia_tri_huy?: number; so_huy?: number;
    /** Phiếu đúng / không đúng (tính trước khi lọc nhóm) + số phiếu từng lý do. */
    dung_khong_dung?: { dung: number; khong_dung: number; dang_do?: number; ly_do: Record<string, number> };
  };
  /** Có khi đang lọc nhóm / tìm: tiền của RIÊNG các phiếu đang hiện trong bảng. */
  dang_xem?: { so_phieu: number; thu_rong: number } | null;
  /** Tổng các dòng khách đang hiện (máy chủ cộng) — dòng TỔNG cuối bảng. */
  tong_khach?: { so_phieu: number; giam_gia: number; da_thu: number; da_hoan: number; chua_tra_lai: number; thu_rong: number; so_khach_con_ton: number };
  khach: KhachHoaDon[];
  viec_ton?: ViecTon[];
  /** Chuyển khoản trong kỳ tách theo tài khoản nhận (máy chủ cộng, 31/10/2026). */
  theo_tai_khoan?: { id: string | null; ten: string; thu: number; huy: number; hoan: number; thuc_thu: number }[];
}
/** Ô "Lọc hoá đơn" — khớp `hoa_don_projection.NHOM_LOC` (máy chủ quyết thuộc nhóm
 *  nào). Chỉ lọc bảng danh sách, không đổi khối số tiền. */
export const NHOM_HOA_DON: Record<string, string> = {
  dung: "Hoá đơn đúng",
  khong_dung: "Không đúng: huỷ, hoàn, đổi hình thức",
  dang_do: "Còn dang dở: nợ, chưa làm, cần kiểm tra",
  giam_gia: "Có giảm giá",
  phieu_huy: "Có phiếu huỷ",
  hoan_tien: "Có hoàn tiền",
  doi_hinh_thuc: "Đổi hình thức thu",
  ck_da_huy: "Huỷ lần chờ chuyển khoản",
  no_khach: "Khách còn nợ",
  no_phong_kham: "Phòng khám còn nợ khách",
};
export const TEN_LECH: Record<string, string> = {
  HUY: "huỷ", HOAN: "trả lại", DOI_HINH_THUC: "đổi hình thức", CAN_DOI_SOAT: "cần đối soát",
  NO_KHACH: "khách nợ", NO_PHONG_KHAM: "nợ khách", HUY_CHO_CK: "huỷ lần chờ CK",
};
export const TRANG_THAI: Record<string, string> = {
  DA_THU: "Đã thu", CHO_CK: "Chờ chuyển khoản", CHO_HOAN: "Chờ hoàn", HOAN_MOT_PHAN: "Hoàn một phần",
  HOAN_TOAN_BO: "Hoàn toàn bộ", DA_HUY: "Đã hủy", CK_DA_HUY: "Huỷ lần chờ CK",
  HON_HOP: "Nhiều trạng thái",
};
export const TEN_SU_KIEN: Record<SuKien["loai"], string> = {
  DOI_HINH_THUC: "Đổi hình thức", BO_DICH_VU: "Bỏ dịch vụ sau thu",
  HOAN_TIEN: "Hoàn tiền", HUY_PHIEU: "Huỷ phiếu", HUY_CHO_CK: "Huỷ lần chờ CK",
};
export const tien = (n: number) => `${n.toLocaleString("vi-VN")}đ`;
export function ngayGio(value: string | null) {
  if (!value) return "Không có dữ liệu";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Không có dữ liệu" : date.toLocaleString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh" });
}
/** Giờ:phút:giây theo giờ VN (mốc thu của từng phiếu). */
export function gio(value: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : date.toLocaleTimeString("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour12: false });
}
/** "5 giờ" / "2 ngày" — đã tồn bao lâu, chỉ để hiển thị. Đếm phần ĐÃ TRỌN
 *  (12,6 ngày = 12 ngày) — cùng cách với cột "Đã tồn (ngày)" trong file Excel. */
export function daTon(value: string | null, bayGio: number = Date.now()) {
  if (!value) return "—";
  const t = new Date(value).getTime();
  if (Number.isNaN(t)) return "—";
  const phut = Math.max(0, Math.floor((bayGio - t) / 60_000));
  if (phut < 60) return `${phut} phút`;
  if (phut < 24 * 60) return `${Math.floor(phut / 60)} giờ`;
  return `${Math.floor(phut / (24 * 60))} ngày`;
}
