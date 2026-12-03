// Bảng thuốc theo lô (Tuyền 03/12/2026): xếp tên thuốc A→Z, các lô của một thuốc nằm
// liền nhau; tên thuốc chỉ vẽ MỘT ô, cao bằng cả nhóm (rowSpan), chữ giữa nhóm, to hơn
// chữ bảng một bậc; giữa các lô cùng thuốc không kẻ ngang, chỉ kẻ ở đầu mỗi thuốc.
// Dùng ở: Kiểm đầu / cuối ca, Thuốc tại quầy, Thuốc trong kho, Chuyển kho, Kiểm kho.

/** So tên theo tiếng Việt, không phân biệt hoa / thường ("ampicillin" cạnh "Amoxicillin"). */
export const soTen = (a: string, b: string) => a.localeCompare(b, "vi", { sensitivity: "base" });

/** Ô tên thuốc (đặt `rowSpan` = `span`). */
export const O_TEN = "px-3 py-2 align-middle text-emph font-medium text-ink";
/** Hàng đầu mỗi thuốc: một đường kẻ ngăn với thuốc trước. */
export const DAU_NHOM = "border-t border-line";

export type DongNhom<T> = {
  r: T;
  /** Khoá nhóm (một thuốc). */
  nhom: string;
  /** Ở dòng đầu nhóm: số dòng của nhóm; các dòng sau: 0 (không vẽ ô tên). */
  span: number;
};

/**
 * Xếp `rows` theo tên A→Z (cùng tên thì theo `khoa`, để hai thuốc trùng tên không
 * xen lô nhau), trong một thuốc theo `phu` (vd hạn gần trước) — rồi tính rowSpan.
 * Không đổi mảng gốc.
 */
export function nhomThuoc<T>(
  rows: readonly T[],
  ten: (r: T) => string,
  khoa: (r: T) => string,
  phu: (a: T, b: T) => number = () => 0,
): DongNhom<T>[] {
  const xep = [...rows].sort(
    (a, b) => soTen(ten(a), ten(b)) || khoa(a).localeCompare(khoa(b)) || phu(a, b),
  );
  const ra: DongNhom<T>[] = xep.map((r) => ({ r, nhom: khoa(r), span: 0 }));
  for (let i = 0; i < ra.length; ) {
    let j = i;
    while (j < ra.length && ra[j].nhom === ra[i].nhom) j += 1;
    ra[i].span = j - i;
    i = j;
  }
  return ra;
}

/** Tên thuốc của một lô: "Tên gốc (biến thể)". */
export const tenThuocLo = (b: {
  drug?: { name_base?: string | null; name_raw?: string | null; variant?: string | null } | null;
}) => `${b.drug?.name_base ?? b.drug?.name_raw ?? "—"}${b.drug?.variant ? ` (${b.drug.variant})` : ""}`;

/** Lô → nhóm theo thuốc (cùng `drug_catalog_id`), hạn gần trước. */
export const nhomLo = <T extends Parameters<typeof tenThuocLo>[0] & {
  drug_catalog_id: string | null;
  expiry_date?: string | null;
  batch_code?: string;
}>(rows: readonly T[]) => nhomThuoc(rows, tenThuocLo, (b) => b.drug_catalog_id ?? tenThuocLo(b), theoHan);

/** Hạn gần trước, chưa có hạn xuống cuối; cùng hạn thì theo mã lô. */
export const theoHan = (
  a: { expiry_date?: string | null; batch_code?: string },
  b: { expiry_date?: string | null; batch_code?: string },
) =>
  (a.expiry_date ?? "9999").localeCompare(b.expiry_date ?? "9999") ||
  (a.batch_code ?? "").localeCompare(b.batch_code ?? "");
