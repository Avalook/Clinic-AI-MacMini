// Kiểu dữ liệu của màn Nhà thuốc — đúng hình `GET /api/v1/pharmacy/ban-thuoc`
// (backend `ban_thuoc_service`, contract tiền–thuốc CP4).
//
// Màn này KHÔNG tự suy luật: giai đoạn của lượt và các nút được phép của từng
// dòng / từng lô đều do máy chủ trả (`giai_doan`, `thao_tac`). Ở đây chỉ có
// nhãn và màu để vẽ.

import type { StatusTone } from "@/components/ui/StatusChip";
import { VN_TZ } from "../../../lib/datetime";
import type { LoBiLoai } from "../../../lib/lo-bi-loai";

export type { LoBiLoai };

export type GiaiDoan =
  | "CHUA_SAN_SANG"
  | "SAN_SANG"
  | "CHO_XAC_MINH"
  | "DA_THU"
  | "CAN_DOI_SOAT"
  | "DA_THU_CU";

export interface LoGoiY {
  drug_batch_id: string;
  batch_code: string;
  expiry_date: string | null;
  unit: string;
  /** Thuốc trên kệ. */
  ton_vat_ly: number;
  /** Số hệ thống dùng để chống bán trùng — chưa phải tên chính thức của kho (HOLD J6). */
  co_the_phan_lo: number;
}

/** Lô còn ở KHO (chưa ra quầy) — chỉ có khi cơ sở bật tách kho / quầy (G7). */
export interface LoKhoCon {
  drug_batch_id: string;
  batch_code: string;
  expiry_date: string | null;
  unit: string;
  ton: number;
}

export interface PhanLo {
  allocation_id: string;
  drug_batch_id: string;
  batch_code: string;
  expiry_date: string | null;
  quantity: number;
  handed_over_qty: number;
  con_giao: number;
  dang_giu: boolean;
  da_ban: boolean;
  /** Đã từng ghi bán (kể cả khi phần chưa giao sau đó đã huỷ). */
  co_sale: boolean;
  thao_tac: { bo: boolean; doi: boolean; giao: boolean };
}

/** Một lần GIAO (DISPENSE) — khách trả thuốc phải chọn đúng lần giao gốc. */
export interface LanGiao {
  dispense_txn_id: string;
  batch_code: string;
  /** Đơn vị của lô: bán 1 hộp thì lần giao ghi 30 gói. */
  don_vi?: string | null;
  so_luong: number;
  luc: string;
  da_tra: number;
  con_tra: number;
  thao_tac: { hoan_tac_giao: boolean };
}

/** Lần giao chưa gán lô (chưa trừ kho) của dòng đơn. */
export interface LanChoGan {
  dong_id: string;
  so_luong: number;
  /** Máy chủ viết sẵn: "1 gói", không phải "0,033 hộp". */
  hien: string;
  luc: string;
  thao_tac: { hoan_tac_giao: boolean };
}

export interface DongDon {
  id: string;
  drug_name_raw: string | null;
  quantity_text: string | null;
  quantity_num: number | null;
  unit: string | null;
  purchased_qty: number | null;
  dispensed_qty: number;
  dispense_status: string | null;
  closed: boolean;
  /** Hết việc: đã chốt hoặc đã giao đủ số mua — máy chủ tính (03/12). */
  xong: boolean;
  /** Lượt đã thu, khách không mua dòng này (bỏ tick ở quầy) — không còn gì để giao. */
  khong_mua?: boolean;
  refusal_reason: string | null;
  dosage_instructions: string | null;
  drug_catalog_id: string | null;
  ten_thuoc_kho: string | null;
  /** Hàng trùng mã vật tư: tồn ở Kho vật tư, không có lô thuốc. */
  la_vat_tu?: boolean;
  hoan_tac_giao_vat_tu?: boolean;
  can_lo: number;
  da_chon: number;
  phan_lo: PhanLo[];
  lo_goi_y: LoGoiY[];
  /** Lô bị loại khỏi gợi ý + lý do (khác đơn vị / khác cơ sở) — chỉ để giải thích. */
  lo_bi_loai?: LoBiLoai[];
  /** "1 hộp = 30 gói" — dòng bán khác đơn vị gốc; máy chủ soạn sẵn. */
  quy_doi?: string | null;
  /** Đã giao đọc theo đơn vị gốc: "15 gói". */
  da_giao_goc?: string | null;
  /** Đơn vị gõ được ở ô Giao: đơn vị đã bán, đơn vị gốc. */
  don_vi_giao?: string[];
  /** Lô thuốc này còn ở kho (tách kho / quầy) — để hiện "chuyển sang quầy?". */
  kho_con?: LoKhoCon[];
  xuat: LanGiao[];
  cho_gan: LanChoGan[];
  /** Đã bán mà chưa giao (mọi lần thu). */
  chua_giao: number;
  /** Phần chưa giao còn thiếu căn cứ (chưa huỷ phiếu, chưa hoàn xong đủ). */
  can_hoan: number;
  thao_tac: {
    xac_dinh_thuoc: boolean;
    khai_so_mua: boolean;
    chon_lo: boolean;
    giao_luong_cu: boolean;
    /** Đã thu, dòng chưa có lô nào — giao luôn, gán lô sau (28/09/2026). */
    giao_khong_lo: boolean;
    tu_choi: boolean;
    chot: boolean;
    huy_chua_giao: boolean;
    /** Dòng đã ghi "khách không lấy" — mở lại được (chưa thu tiền, chưa giao). */
    mo_lai?: boolean;
  };
}

export interface LuotThuoc {
  visit_id: string;
  ten_khach: string | null;
  /** Số booking (lúc đặt) + số check-in (quầy cấp) — `components/ui/SoLuot`. */
  so_booking?: number | null;
  so_tiep_don?: number | null;
  patient_code: string | null;
  phone: string | null;
  kham_xong: boolean;
  /** V8: lượt BÁN LẺ — khách chỉ đến mua thuốc (không khám, không hàng chờ). */
  ban_le?: boolean;
  giai_doan: GiaiDoan;
  lan_thu: {
    payment_cycle_id: string;
    status: string;
    method: string | null;
    can_doi_soat: boolean;
  } | null;
  dong: DongDon[];
  /** Có ít nhất một dòng ghi "khách không lấy" được — nút cả đơn (máy chủ quyết). */
  khong_lay_ca_don?: boolean;
  /** Có ít nhất một dòng "khách không lấy" mở lại được. */
  mo_lai_ca_don?: boolean;
}

export interface ThuocDanhMuc {
  id: string;
  name_base: string;
  variant: string | null;
}

export interface ManNhaThuoc {
  luot: LuotThuoc[];
  danh_muc: ThuocDanhMuc[];
  hom_nay: string;
  /** Người xem có được ghi ở nhà thuốc không — máy chủ đã AND vào mọi nút. */
  co_quyen_ghi: boolean;
  /** V8: được mở lượt "Khách mua thuốc" (lego nhà thuốc hoặc thu tiền). */
  duoc_mo_ban_le?: boolean;
  /** V8: được kê thêm + thu tiền thuốc ngay tại quầy (lego Thu tiền thuốc). */
  duoc_thu_thuoc?: boolean;
  /** Còn lượt trong cửa sổ không dựng (chạm trần `tran` lượt) — màn nói ra. */
  bi_cat?: boolean;
  tran?: number;
  /** Số lượt còn việc trong cửa sổ (máy chủ đếm). */
  tong?: number;
  /** Lượt còn việc CŨ hơn cửa sổ — không dựng, tìm theo tên / mã / SĐT. */
  luot_cu_an?: number;
  cua_so_ngay?: number;
  /** Từ khoá máy chủ đã tìm (`?tim=`) — null = màn thường. */
  tim?: string | null;
  /** Ô tìm khớp quá nhiều khách — chỉ hiện một phần, màn bảo gõ thêm. */
  tim_bi_cat?: boolean;
}

export const GIAI_DOAN: Record<GiaiDoan, { nhan: string; tone: StatusTone; giai_thich: string }> = {
  CHUA_SAN_SANG: {
    nhan: "Chờ bác sĩ khám xong",
    tone: "skipped",
    giai_thich:
      "Bác sĩ chưa bấm Khám xong — đơn còn có thể thay đổi. Chỉ xem; chưa chọn lô.",
  },
  SAN_SANG: {
    // 28/09: lô không bắt buộc nữa — nhãn nói việc đang chờ, không bắt chọn lô.
    nhan: "Chờ thu tiền",
    tone: "ready",
    giai_thich:
      "Xác định thuốc trong kho và số khách mua. Khi giao, máy tự chọn lô hết hạn sớm nhất và trừ kho; kho chưa có lô thì vẫn thu tiền và giao được — gán lô sau ở Kho thuốc.",
  },
  CHO_XAC_MINH: {
    nhan: "Chờ xác minh chuyển khoản",
    tone: "assigned",
    giai_thich:
      "Khách chuyển khoản / QR, thu ngân chưa xác minh. Các lô đang được giữ; chỉ đổi lô được.",
  },
  DA_THU: {
    // Tuyền 03/12: "tạo bill thu tiền là giao thuốc rồi" — thu xong máy tự giao.
    nhan: "Đã thu",
    tone: "in_progress",
    giai_thich:
      "Tiền thuốc đã thu — máy tự giao phần khách mua và trừ kho; dòng khách không mua không cần làm gì. Dòng nào còn \"Chưa giao\" là máy chưa giao được (thiếu lô) — bấm Giao.",
  },
  CAN_DOI_SOAT: {
    nhan: "Cần đối soát",
    tone: "blocked",
    giai_thich:
      "Đã nhận tiền nhưng chưa ghi bán được thuốc (lô không còn bán được). Không giao — báo quản lý đối soát.",
  },
  DA_THU_CU: {
    nhan: "Đã thu (luồng cũ)",
    tone: "in_progress",
    giai_thich: "Lần thu trước khi có phân lô. Cấp thuốc theo cách cũ.",
  },
};

/** Lượt có phiếu thu ngay trên màn: thẻ từng dòng chỉ hiện khi phiếu thu không
 * làm thay được — dòng chưa gắn thuốc kho, hoặc đã thu mà máy chưa giao xong
 * (thiếu lô / cần đối soát). Còn lại (tick, số lượng, khách không lấy, huỷ) phiếu
 * thu làm hết — Tuyền 03/12: "xoá phần ở dưới". Cờ `xong` do máy chủ tính. */
export const canTheDong = (l: LuotThuoc, d: DongDon) =>
  d.drug_catalog_id === null ||
  (!d.xong && (l.giai_doan === "DA_THU" || l.giai_doan === "CAN_DOI_SOAT" || l.giai_doan === "DA_THU_CU"));

export const NHAN_CAP: Record<string, string> = {
  CHUA_CAP: "Chưa giao",
  CAP_MOT_PHAN: "Đã giao một phần",
  CAP_DU: "Đã giao đủ",
  TU_CHOI: "Khách không lấy",
};

export const fmtSo = (n: number | null | undefined) =>
  n === null || n === undefined
    ? "—"
    : new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 3 }).format(n);

/** Ngày dạng "YYYY-MM-DD" (hạn dùng) — nửa đêm UTC là 07:00 giờ VN, cùng ngày. */
export const fmtNgay = (iso: string | null) =>
  !iso || Number.isNaN(Date.parse(iso))
    ? "—"
    : new Date(iso).toLocaleDateString("vi-VN", { timeZone: VN_TZ });
