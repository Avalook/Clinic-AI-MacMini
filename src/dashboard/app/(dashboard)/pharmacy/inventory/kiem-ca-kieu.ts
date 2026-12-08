// Kiểu dữ liệu + lời gọi API của màn Kiểm kê (`KiemKeCa.tsx`) — tách ra 20/11/2026
// để màn không vượt trần dòng.

import type { LoPhieu } from "./dong-kiem-ca";

export type Ca = "SANG" | "CHIEU" | "TOI";
/** DAU / CUOI / DOT_XUAT: phiếu cũ (trước 08/12/2026), chỉ còn để xem và sửa. */
export type Loai = "KIEM_KE" | "DAU" | "CUOI" | "DOT_XUAT";
/** Máy chủ trả lời (`kiem_ke/lan.cach_sua`): thêm bản sửa theo cách nào. */
export type CachSua = "THUONG" | "CHI_GHI_SO" | "PHAI_HOAN_TAC";

export interface DongKiem {
  drug_catalog_id: string;
  ten: string;
  ma_hang: string | null;
  don_vi: string;
  dem: number;
  ton_may: number | null;
  lech: number | null;
  giao_chua_gan_lo: number | null;
  ly_do: string | null;
  chua_ap: number | null;
  chua_ap_ly_do: string | null;
  /** Có giá trị = phiếu từ 31/10: chốt đã ghi sổ, không còn bước điều chỉnh riêng. */
  giao_da_tach: number | null;
  /** Số từng lô (đếm theo lô, 02/12/2026); rỗng = phiếu đếm theo thuốc. */
  lo?: LoPhieu[];
}

/** Dòng lệch máy chủ tính trước khi chốt. */
export interface DongLech {
  drug_catalog_id: string;
  don_vi: string;
  ten: string;
  dem: number;
  ton_may: number;
  giao_chua_gan_lo: number;
  lech: number;
  lo?: { batch_code: string; dem: number; ton_may: number; lech: number }[];
}

export interface Phieu {
  id: string;
  ngay: string;
  ca: Ca;
  loai: Loai;
  trang_thai: "NHAP" | "CHOT";
  phien_ban: number;
  phieu_truoc_id: string | null;
  phieu_sau_id: string | null;
  ly_do_sua: string | null;
  mot_phan: boolean;
  dung_so_ca_truoc: boolean;
  /** Bản sửa chỉ ghi số: tồn giữ theo lần kiểm sau (Q2, 08/12). */
  chi_ghi_so: boolean;
  chot_luc: string | null;
  moc_ton_luc: string | null;
  dieu_chinh_luc: string | null;
  dieu_chinh_ly_do: string | null;
  hoan_tac_luc: string | null;
  nguoi_chot: string | null;
  nguoi_dieu_chinh: string | null;
  dong: DongKiem[];
}

export interface TomTat {
  id: string;
  ngay: string;
  ca: Ca;
  loai: Loai;
  trang_thai: "NHAP" | "CHOT";
  phien_ban: number;
  phieu_truoc_id: string | null;
  phieu_sau_id: string | null;
  ly_do_sua: string | null;
  so_lech: number;
  so_chua_ap: number;
  chot_luc: string | null;
  tao_luc: string;
  chi_ghi_so: boolean;
  dieu_chinh_luc: string | null;
  hoan_tac_luc: string | null;
  /** Máy chủ xếp sẵn (`kiem_ke/danh_sach.xep_lan`): phiếu thuộc lần nào, lần thứ mấy. */
  goc_id: string;
  lan_thu: number | null;
  nhan_lan: string | null;
  /** null = chưa chốt hoặc đã có bản sửa sau. */
  cach_sua: CachSua | null;
  /** Máy chủ tính (`kiem_ke/danh_sach`): còn hoàn tác điều chỉnh tồn được không. */
  co_the_hoan_tac: boolean;
  /** Máy chủ tính (`permissions/kho_quay.sua_lan_duoc`): người đang xem sửa được lần
   *  này không — nháp: Thủ kho / đang trực; đã chốt: Thủ kho / trực ĐÚNG ngày + ca. */
  sua_duoc: boolean;
}

export interface Nhac {
  ngay: string;
  so_lan: number;
  chua_kiem: boolean;
  lan_cuoi_luc: string | null;
}

/** Kết quả nút "Chép số lần kiểm gần nhất" (`kiem_ke/lan.chep_lan_gan_nhat`). */
export interface KetQuaChep {
  da_chep: number;
  giu_tay: number;
  nguon_chot_luc: string;
}

export interface KetQuaDieuChinh {
  bo_qua: { ly_do: string }[];
}

export type KetQua<T> = { ok: true; data: T } | { ok: false; loi: string | null };

export async function goi<T>(method: "GET" | "POST", url: string, body?: unknown): Promise<KetQua<T>> {
  try {
    const r = await fetch(url, {
      method,
      cache: "no-store",
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const d = (await r.json().catch(() => null)) as
      | (T & { message?: string; detail?: unknown; error?: string })
      | null;
    if (r.ok && d) return { ok: true, data: d };
    const ct = typeof d?.detail === "string" ? d.detail : null;
    const thongDiep = d?.message ?? ct ?? d?.error ?? "Máy chủ từ chối.";
    const loiKyThuat = /mã lỗi\s*[a-f\d-]+|lỗi chưa lường trước/i.test(thongDiep);
    return {
      ok: false,
      loi: loiKyThuat ? null : thongDiep,
    };
  } catch {
    return { ok: false, loi: "Mất kết nối — CHƯA lưu." };
  }
}
