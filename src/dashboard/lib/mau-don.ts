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

/** Bấm một mẫu = đơn CHUYỂN HẲN thành mẫu đó (Tuyền 09/12/2026: "chọn đơn 1 rồi chọn
 *  đơn 2 thì là đơn 2 luôn", kể cả thuốc đã tự thêm từ kho). Thuốc không có trong mẫu
 *  bị bỏ khỏi đơn. Mọi dòng: tên / giá / ĐVT theo ô chọn thuốc hôm nay (`dongTuMau`);
 *  số lượng, đường dùng, cách dùng, lưu ý theo ĐƠN MẪU — kể cả thuốc đơn đang có
 *  (staging 09/12: Đơn gần nhất → Phổ biến 1 mà Femoston giữ 1 hộp thay vì 2). Thuốc
 *  đơn đang có chỉ giữ `id` của dòng: cùng giá trị thì máy chủ coi là không đổi, khỏi
 *  đính chính vô cớ một dòng có thể đã thu tiền. */
export function donTheoMau(
  mau: MauDon,
  mauThuoc: readonly MauThuoc[],
  dangCo: readonly DongThuoc[],
): DongThuoc[] {
  const ra: DongThuoc[] = [];
  const da = new Set<string>();
  for (const r of mau.dong) {
    if (da.has(r.drug_catalog_id)) continue;
    da.add(r.drug_catalog_id);
    const giu = dangCo.find((d) => d.drug_catalog_id === r.drug_catalog_id);
    const cu = dongTuDon({ ...r, id: "" });
    const m = mauThuoc.find((x) => x.drug_catalog_id === r.drug_catalog_id);
    const goc = m ? dongTuMau(m) : cu;
    ra.push({
      ...goc,
      id: giu?.id ?? null,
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

/** Mẫu mà đơn đang khớp ĐÚNG bộ thuốc (để tô nút đang chọn). Tính ra từ đơn, không
 *  nhớ "vừa bấm nút nào": thêm / bỏ một thuốc tay là đơn không còn là mẫu đó nữa. */
export function mauDangKhop(ds: readonly MauDon[], dong: readonly DongThuoc[]): string | null {
  const bo = new Set(dong.map((d) => d.drug_catalog_id ?? ""));
  if (bo.size === 0 || bo.size !== dong.length || bo.has("")) return null;
  const khop = ds.find(
    (m) => m.dong.length === bo.size && m.dong.every((r) => bo.has(r.drug_catalog_id)),
  );
  return khop?.ma ?? null;
}

/** Bấm nút "Thuốc có ở kho / quầy" ở hàng nút mẫu. Nút kho cũng là một lựa chọn như
 *  các mẫu (Tuyền 09/12: "chuyển về nút thuốc trong kho thì đơn kê sẵn phải mất"):
 *  đơn đang ĐÚNG một mẫu → đơn về trống + mở kho để kê tuỳ ý. Đơn đã là đơn tự kê
 *  (không khớp mẫu nào, hoặc trống) → chỉ mở/đóng danh sách kho, không xoá gì. */
export function bamNutKho(dangKhop: string | null, dangMo: boolean): { xoaDon: boolean; mo: boolean } {
  if (dangKhop) return { xoaDon: true, mo: true };
  return { xoaDon: false, mo: !dangMo };
}

/** Dòng phụ dưới tên nút — CHỈ "Đơn gần nhất" có ("kê 05/12/2026"); ba nút Phổ biến
 *  không có dòng phụ (Tuyền 09/12: bỏ "N lần / 90 ngày"). */
export function chuPhuMau(mau: MauDon): string | null {
  if (mau.loai !== "gan_nhat") return null;
  return mau.ngay ? `kê ${mau.ngay}` : "lần khám trước";
}

/** Danh sách thuốc của mẫu, để hiện khi rê chuột lên nút. */
export function chuThuocMau(mau: MauDon): string {
  return mau.dong.map((d) => `${d.drug_name_raw ?? ""}${d.quantity ? ` · ${d.quantity}` : ""}`).join("\n");
}
