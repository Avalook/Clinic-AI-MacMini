// Dòng thuốc KHOÁ vì hết hàng (Tuyền 30/11) — hàm thuần, màn chỉ đọc cờ máy chủ
// (`thuoc.hoa_don_thuoc`): `khoa`, `ly_do_khoa`, `sua_so_mo_khoa`. Không suy luật ở đây.

/** Phần của một dòng hoá đơn (`hoa_don.*.dong[]`) mà quầy thu đọc. */
export interface DongCoKhoa {
  source_id: string;
  ten: string;
  so_luong: number;
  don_vi: string | null;
  don_gia: number | null;
  thanh_tien: number | null;
  ben_thu: "CLINIC" | "EXTERNAL_PARTNER";
  van_de: string | null;
  // Tuỳ chọn: chỉ dòng THUỐC có (hoá đơn thuốc); dòng dịch vụ / khám / vật tư thì máy
  // chủ không trả — thiếu = không khoá.
  /** Máy chủ: dòng thuốc chưa thu mà QUẦY không đủ (kho còn cũng khoá, 08/12). */
  khoa?: boolean;
  ly_do_khoa?: string | null;
  /** Máy chủ: lý do là "Chỉ còn N" — hạ số lượng còn N là mở khoá. */
  sua_so_mo_khoa?: boolean;
  /** Máy chủ: quầy không còn gì bán được (03/12; từ 08/12 kho còn cũng tính) — ô "Khách lấy" để trống, tích lại
   *  bị máy chủ từ chối (409). */
  het_hang?: boolean;
}

/** Lý do khoá của một dòng đơn + sửa số có mở khoá được không (chép cờ máy chủ). */
export interface KhoaDong {
  lyDo: string;
  suaSoMoKhoa: boolean;
  hetHang: boolean;
}

/** Câu khi tích một dòng hết hàng — cùng chữ với máy chủ (`hoa_don_thuoc.CAU_HET_HANG`). */
export const CAU_HET_HANG = "Thuốc đã hết hàng — không thu dòng này.";

/** {id dòng đơn: khoá} — cho ô "Khách lấy thuốc nào?" (`ChinhDonQuay`). */
export function lyDoKhoaTheoDong(dong: DongCoKhoa[] | undefined): Record<string, KhoaDong> {
  const ra: Record<string, KhoaDong> = {};
  for (const d of dong ?? []) {
    if (d.khoa && d.ly_do_khoa) {
      ra[d.source_id] = { lyDo: d.ly_do_khoa, suaSoMoKhoa: !!d.sua_so_mo_khoa, hetHang: !!d.het_hang };
    }
  }
  return ra;
}

/** Ô số lượng của dòng có khoá theo không: dòng khoá mà sửa số không mở được. */
export function khoaOSo(k: KhoaDong | undefined): boolean {
  return !!k && !k.suaSoMoKhoa;
}
