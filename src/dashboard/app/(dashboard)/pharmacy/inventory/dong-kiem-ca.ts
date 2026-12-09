// Dòng cần đếm ở Kiểm đầu / cuối ca: mỗi LÔ QUẦY CÒN THUỐC một dòng (Tuyền duyệt
// 02/12/2026 — đếm theo lô, lệch ghi thẳng vào đúng lô), cộng các dòng đã nằm trong
// phiếu đang mở. Lô quầy tồn 0 không vào: trưa 16/11 chuyển tồn quầy về kho để lại
// 145 lô QUẦY rỗng, màn đòi đếm ~100 thuốc quầy không có (Tuyền: quầy chỉ hiện thuốc
// đã chuyển sang). Phiếu cũ / bản sửa đếm theo thuốc (không có lô) vẫn hiện một dòng
// mỗi (thuốc, đơn vị) như trước.

import { nhomThuoc, theoHan } from "./nhom-thuoc";

export type LoKiem = {
  id?: string;
  batch_code?: string;
  expiry_date?: string | null;
  drug_catalog_id: string | null;
  unit: string;
  noi_chua?: string | null;
  quantity_on_hand: number | string;
  drug?: { name_base?: string | null; name_raw?: string | null; variant?: string | null } | null;
};

/** Số đếm một lô trong phiếu (máy chủ trả trong `dong[].lo`). */
export type LoPhieu = {
  drug_batch_id: string;
  batch_code: string;
  expiry_date: string | null;
  dem?: number | string;
  ton_may?: number | null;
  lech?: number | null;
  chua_ap?: number | null;
  /** Máy chủ tính (`kiem_ke/chep.py`): số chép từ lần nguồn, và còn nguyên chưa đếm lại. */
  chep_goc?: number | string | null;
  chep_chua_dem?: boolean;
  /** Đã đếm lại, số khác số chép (09/12) — màn chỉ tô theo cờ này, không tự so số. */
  chep_khac?: boolean;
};

export type DongPhieuKiem = { drug_catalog_id: string; don_vi: string; ten: string; lo?: LoPhieu[] };

export type DongCanDem = {
  khoa: string;
  thuoc: string;
  ten: string;
  dv: string;
  /** Có = dòng một lô (gửi `drug_batch_id`); không = dòng theo thuốc (phiếu cũ). */
  lo?: string;
  maLo?: string;
  han?: string | null;
  /** Dòng đầu của thuốc — chỉ dòng này hiện tên thuốc. */
  dauNhom?: boolean;
  /** Ở dòng đầu: số dòng (lô) của thuốc — rowSpan ô tên; dòng sau: 0. */
  span?: number;
};

export const khoaDong = (thuoc: string, dv: string, lo?: string) =>
  `${thuoc}|${dv.trim().toLowerCase()}${lo ? `|${lo}` : ""}`;

/** Hạn "YYYY-MM-DD" → "dd/mm/yyyy"; thiếu → "—". */
export const hanNgan = (iso: string | null | undefined) =>
  iso && /^\d{4}-\d{2}-\d{2}/.test(iso) ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "—";

export function dongCanDem(batches: LoKiem[], dongPhieu: DongPhieuKiem[]): DongCanDem[] {
  const m = new Map<string, DongCanDem>();
  const coLo = new Set<string>();
  const them = (d: DongCanDem) => {
    if (m.has(d.khoa)) return;
    m.set(d.khoa, d);
    if (d.lo) coLo.add(khoaDong(d.thuoc, d.dv));
  };
  for (const b of batches) {
    if (b.noi_chua === "KHO" || !b.drug_catalog_id || !(Number(b.quantity_on_hand) > 0)) continue;
    const bien = b.drug?.variant ? ` (${b.drug.variant})` : "";
    const ten = `${b.drug?.name_base ?? b.drug?.name_raw ?? "—"}${bien}`;
    if (!b.id) {
      them({ khoa: khoaDong(b.drug_catalog_id, b.unit), thuoc: b.drug_catalog_id, ten, dv: b.unit });
      continue;
    }
    them({
      khoa: khoaDong(b.drug_catalog_id, b.unit, b.id),
      thuoc: b.drug_catalog_id,
      ten,
      dv: b.unit,
      lo: b.id,
      maLo: b.batch_code,
      han: b.expiry_date ?? null,
    });
  }
  for (const d of dongPhieu) {
    for (const l of d.lo ?? []) {
      them({
        khoa: khoaDong(d.drug_catalog_id, d.don_vi, l.drug_batch_id),
        thuoc: d.drug_catalog_id,
        ten: d.ten,
        dv: d.don_vi,
        lo: l.drug_batch_id,
        maLo: l.batch_code,
        han: l.expiry_date,
      });
    }
  }
  for (const d of dongPhieu) {
    // Dòng theo thuốc của phiếu cũ: thuốc nay đã có dòng lô thì đếm theo lô.
    if (!d.lo?.length && !coLo.has(khoaDong(d.drug_catalog_id, d.don_vi))) {
      them({ khoa: khoaDong(d.drug_catalog_id, d.don_vi), thuoc: d.drug_catalog_id, ten: d.ten, dv: d.don_vi });
    }
  }
  return nhomLai([...m.values()]);
}

const nhomLai = (rows: DongCanDem[]): DongCanDem[] =>
  nhomThuoc(
    rows,
    (d) => d.ten,
    (d) => khoaDong(d.thuoc, d.dv),
    (a, b) => theoHan({ expiry_date: a.han, batch_code: a.maLo }, { expiry_date: b.han, batch_code: b.maLo }),
  ).map(({ r, span }) => ({ ...r, dauNhom: span > 0, span }));

/** Lọc dòng đang hiện (tìm thuốc, chip lọc) rồi tính lại nhóm — lọc theo LÔ làm rơi dòng
 *  đầu nhóm (ô tên thuốc) và sai rowSpan nếu giữ nhóm cũ. Chỉ lọc hiển thị; lưu vẫn gửi
 *  mọi dòng của `dongCuaPhieu`. */
export const locDong = (hang: DongCanDem[], giu: (d: DongCanDem) => boolean): DongCanDem[] =>
  nhomLai(hang.filter(giu));

/** Một dòng đếm theo cờ máy chủ: "chua" = ô trống hoặc số chép chưa đếm lại; "khac" =
 *  đếm lại ra số khác số chép (`chep_khac`); "xong" = còn lại. */
export function trangDem(
  dongPhieu: (DongPhieuKiem & { chep_chua_dem?: boolean; chep_khac?: boolean })[],
  d: DongCanDem,
  nhap: string | undefined,
): "chua" | "khac" | "xong" {
  const { dong, lo } = soCuaDong(dongPhieu, d);
  const s = d.lo ? lo : dong;
  if ((nhap ?? "").trim() === "" || s?.chep_chua_dem) return "chua";
  return s?.chep_khac ? "khac" : "xong";
}

/** Dòng màn HIỆN — và cũng là dòng GỬI khi lưu / chốt (một nguồn). Đã chốt / bản sửa:
 * chỉ dòng của phiếu (từng lô nếu đếm theo lô), không thêm lô quầy. 03/12: hai nguồn
 * lệch — màn hiện dòng theo thuốc của bản sửa, lúc gửi lại lấy dòng lô quầy (thuốc có
 * lô bỏ dòng theo thuốc) → số đã nhập không khớp dòng nào, "Chưa đếm thuốc nào". */
export function dongCuaPhieu(
  batches: LoKiem[],
  phieu: { dong?: DongPhieuKiem[]; phieu_truoc_id?: string | null; trang_thai?: string } | null,
): DongCanDem[] {
  const dong = phieu?.dong ?? [];
  return phieu?.trang_thai === "CHOT" || phieu?.phieu_truoc_id ? dongCanDem([], dong) : dongCanDem(batches, dong);
}

/** Ô nhập lúc nạp phiếu: số từng lô, hoặc số theo thuốc với phiếu cũ. */
export function soDaNhap(dongPhieu: (DongPhieuKiem & { dem: number | string })[]): Record<string, string> {
  return Object.fromEntries(
    dongPhieu.flatMap((d) =>
      d.lo?.length
        ? d.lo.map((l) => [khoaDong(d.drug_catalog_id, d.don_vi, l.drug_batch_id), String(l.dem ?? "")])
        : [[khoaDong(d.drug_catalog_id, d.don_vi), String(d.dem)]],
    ),
  );
}

/** Dòng phiếu (theo thuốc) và lô (nếu có) mà một dòng đang hiện ứng với. */
export function soCuaDong<D extends DongPhieuKiem>(dongPhieu: D[], d: DongCanDem): { dong?: D; lo?: LoPhieu } {
  const dong = dongPhieu.find((x) => khoaDong(x.drug_catalog_id, x.don_vi) === khoaDong(d.thuoc, d.dv));
  return { dong, lo: d.lo ? dong?.lo?.find((l) => l.drug_batch_id === d.lo) : undefined };
}
