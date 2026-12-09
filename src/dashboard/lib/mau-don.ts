// Mẫu đơn gợi ý ở khối Đơn thuốc (Tuyền 09/12/2026): đơn gần nhất của khách + ba
// đơn hay dùng nhất của phòng khám. Máy chủ chọn mẫu và bỏ sẵn thuốc không kê được
// (`services/thuoc/mau_don_goi_y.py`); tệp này chỉ đổi dòng mẫu thành dòng đơn.

import type { CachDungCT } from "./cach-dung.ts";
import { dongTuDon, dongTuMau, type DongThuoc, type MauThuoc } from "./phieu-kham.ts";

export interface DongMauDon {
  drug_catalog_id: string;
  drug_name_raw: string | null;
  quantity: string | null;
  dosage_instructions: string | null;
  caution: string | null;
  cach_dung_ct: CachDungCT | null;
  dvt_kho: string | null;
}

export interface MauDon {
  ma: string;
  loai: "gan_nhat" | "pho_bien";
  tieu_de: string;
  /** Ngày kê (dd/mm/yyyy) — chỉ mẫu "gần nhất của khách". */
  ngay: string | null;
  /** Số lượt đã kê đúng bộ thuốc này — chỉ mẫu "hay dùng". */
  so_lan: number | null;
  /** Số dòng của đơn gốc bị bỏ vì hôm nay không kê được. */
  so_dong_bo: number;
  dong: DongMauDon[];
}

export interface MauDonGoiY {
  so_ngay: number;
  mau: MauDon[];
}

/** Dòng mẫu → dòng đơn MỚI để thêm vào đơn đang kê. Thuốc đã có trong đơn thì bỏ
 *  qua (không ghi đè chữ người kê đã gõ). Tên / giá / ĐVT lấy theo ô chọn thuốc
 *  hôm nay (`dongTuMau`); số lượng, đường dùng, cách dùng, lưu ý theo đơn mẫu. */
export function dongThemTuMau(
  mau: MauDon,
  mauThuoc: readonly MauThuoc[],
  dangCo: readonly DongThuoc[],
): DongThuoc[] {
  const da = new Set(dangCo.map((d) => d.drug_catalog_id).filter(Boolean));
  const ra: DongThuoc[] = [];
  for (const r of mau.dong) {
    if (da.has(r.drug_catalog_id)) continue;
    da.add(r.drug_catalog_id);
    const cu = dongTuDon({ ...r, id: "" });
    const m = mauThuoc.find((x) => x.drug_catalog_id === r.drug_catalog_id);
    const goc = m ? dongTuMau(m) : cu;
    ra.push({
      ...goc,
      id: null,
      duong_dung: cu.duong_dung || goc.duong_dung,
      so_luong: cu.so_luong,
      don_vi: cu.don_vi || goc.don_vi,
      cach_dung: cu.cach_dung,
      luu_y: cu.luu_y,
      cach_dung_ct: cu.cach_dung_ct,
      thanh_tien: null,
    });
  }
  return ra;
}

/** Dòng phụ dưới tên mẫu: "kê 12 lần / 90 ngày" hoặc "kê ngày 05/12/2026". */
export function chuPhuMau(mau: MauDon, soNgay: number): string {
  if (mau.loai === "gan_nhat") return mau.ngay ? `kê ngày ${mau.ngay}` : "lần khám trước";
  return `kê ${mau.so_lan ?? 0} lần / ${soNgay} ngày`;
}
