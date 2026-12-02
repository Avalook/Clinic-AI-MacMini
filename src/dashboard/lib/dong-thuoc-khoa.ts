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
  /** Máy chủ: dòng thuốc chưa thu mà quầy + kho không đủ — không thu được. */
  khoa?: boolean;
  ly_do_khoa?: string | null;
  /** Máy chủ: lý do là "Chỉ còn N" — hạ số lượng còn N là mở khoá. */
  sua_so_mo_khoa?: boolean;
}

/** Lý do khoá của một dòng đơn + sửa số có mở khoá được không (chép cờ máy chủ). */
export interface KhoaDong {
  lyDo: string;
  suaSoMoKhoa: boolean;
}

/** {id dòng đơn: khoá} — cho ô "Khách lấy thuốc nào?" (`ChinhDonQuay`). */
export function lyDoKhoaTheoDong(dong: DongCoKhoa[] | undefined): Record<string, KhoaDong> {
  const ra: Record<string, KhoaDong> = {};
  for (const d of dong ?? []) {
    if (d.khoa && d.ly_do_khoa) ra[d.source_id] = { lyDo: d.ly_do_khoa, suaSoMoKhoa: !!d.sua_so_mo_khoa };
  }
  return ra;
}

/** Ô số lượng của dòng có khoá theo không: dòng khoá mà sửa số không mở được. */
export function khoaOSo(k: KhoaDong | undefined): boolean {
  return !!k && !k.suaSoMoKhoa;
}
