import { taoXlsx, type GiaTriO, type TrangTinh, type VungGop } from "./xlsx-don-gian.ts";

export type OExcel = string | number | null | undefined;

/** Một ô đã đọc từ bảng: chữ, ô gộp mấy hàng/cột, có bị bỏ không, số thô (nếu có). */
export interface ODoc {
  chu: string;
  hang?: number;
  cot?: number;
  boQua?: boolean;
  so?: number;
}

/** Ô trên lưới đều cột. `goc` = mã ô gốc trên màn: các ô cùng `goc` là MỘT ô gộp. */
export interface OLuoi {
  chu: string;
  goc: number;
  so?: number;
}

/** Trải bảng có ô gộp (rowSpan/colSpan) thành lưới đều cột: ô gộp nhiều hàng
 *  (tên thuốc gộp cho các lô, mã phiếu gộp cho các dòng thuốc) có mặt ở MỌI hàng nó
 *  phủ — thiếu bước này các lô sau lệch sang trái một cột. Ô gộp nhiều cột chỉ giữ
 *  chữ ở cột đầu. Ô `boQua` thành rỗng (vẫn giữ chỗ để cột không lệch). */
export function traiLuoiGoc(hang: readonly (readonly ODoc[])[]): OLuoi[][] {
  const treo: { con: number; o: OLuoi }[] = [];
  let dem = 0;
  return hang.map((oHang) => {
    const ra: OLuoi[] = [];
    let cot = 0;
    const lapTreo = () => {
      while ((treo[cot]?.con ?? 0) > 0) {
        ra[cot] = treo[cot].o;
        treo[cot].con -= 1;
        cot += 1;
      }
    };
    for (const o of oHang) {
      lapTreo();
      const goc = dem++;
      const soHang = Math.max(1, o.hang ?? 1);
      for (let k = 0; k < Math.max(1, o.cot ?? 1); k += 1) {
        const oLuoi: OLuoi = k === 0 && !o.boQua ? { chu: o.chu, goc, so: o.so } : { chu: "", goc };
        ra[cot] = oLuoi;
        if (soHang > 1) treo[cot] = { con: soHang - 1, o: oLuoi };
        cot += 1;
      }
    }
    lapTreo();
    return Array.from(ra, (x) => x ?? { chu: "", goc: dem++ });
  });
}

export const traiLuoi = (hang: readonly (readonly ODoc[])[]): string[][] =>
  traiLuoiGoc(hang).map((h) => h.map((o) => o.chu));

/** Cột giữ lại: bỏ cột thao tác — tiêu đề trống VÀ không dòng nào có chữ (nút đã gỡ). */
function cotGiu(tieuDe: readonly string[], dong: readonly (readonly string[])[]): number[] {
  const soCot = Math.max(tieuDe.length, ...dong.map((d) => d.length));
  return Array.from({ length: soCot }, (_, i) => i).filter(
    (i) => Boolean(tieuDe[i]) || dong.some((d) => Boolean(d[i])),
  );
}

export function boCotTrong(tieuDe: string[], dong: string[][]): { tieuDe: string[]; dong: string[][] } {
  const giu = cotGiu(tieuDe, dong);
  return { tieuDe: giu.map((i) => tieuDe[i] || `Cột ${i + 1}`), dong: dong.map((d) => giu.map((i) => d[i] ?? "")) };
}

/** Vùng gộp của Excel: mỗi ô gốc phủ > 1 ô trên lưới (sau khi đã bỏ hàng/cột) thành
 *  một vùng. Hàng bỏ đi ở giữa chỉ làm vùng ngắn lại — các ô còn lại vẫn liền nhau.
 *  Toạ độ hàng cộng `dau` (dòng tiêu đề). */
export function vungGop(dong: readonly (readonly OLuoi[])[], dau = 1): VungGop[] {
  const vung = new Map<number, VungGop>();
  dong.forEach((h, r) => h.forEach((o, c) => {
    const v = vung.get(o.goc);
    if (!v) vung.set(o.goc, { r1: r + dau, c1: c, r2: r + dau, c2: c });
    else { v.r2 = Math.max(v.r2, r + dau); v.c2 = Math.max(v.c2, c); }
  }));
  return [...vung.values()].filter((v) => v.r2 > v.r1 || v.c2 > v.c1);
}

const SO_NGUYEN = /^-?(0|[1-9]\d{0,14})$/;

/** Ô bị ô gộp phía trên / bên trái phủ — Excel chỉ hiện ô đầu vùng gộp, ô này để rỗng. */
const biPhu = (luoi: readonly (readonly OLuoi[])[], r: number, c: number): boolean =>
  luoi[r - 1]?.[c]?.goc === luoi[r][c].goc || luoi[r][c - 1]?.goc === luoi[r][c].goc;

/** Giá trị ghi vào Excel. Ô có số thô (`data-excel-value`) ghi số. Ô chữ chỉ thành số
 *  khi CẢ CỘT là số nguyên không có số 0 đầu — cột Mã lô có "030629" hay "M00570" giữ
 *  nguyên chữ, không bị Excel cắt số 0 hay căn lệch nhau. Ô bị phủ để rỗng. */
export function giaTriTrang(dong: readonly (readonly OLuoi[])[]): GiaTriO[][] {
  const soCot = Math.max(0, ...dong.map((h) => h.length));
  const cotSo = Array.from({ length: soCot }, (_, c) => {
    const co = dong.map((h) => h[c]).filter((o) => o && (o.so != null || o.chu));
    return co.length > 0 && co.every((o) => o.so != null || SO_NGUYEN.test(o.chu));
  });
  return dong.map((h, r) => h.map((o, c) => {
    if (biPhu(dong, r, c)) return "";
    if (o.so != null) return o.so;
    return cotSo[c] && SO_NGUYEN.test(o.chu) ? Number(o.chu) : o.chu;
  }));
}

/** Gộp chữ đã tách: bỏ " · " thừa ở đầu/cuối và lặp liền nhau. */
export const gonChu = (s: string): string =>
  s.replace(/\s+/g, " ").replace(/( ?· ?)+/g, " · ").replace(/^ ?· ?| ?· ?$/g, "").trim();

/** Chữ của một ô như người đọc thấy. `data-excel-value` thay chữ bằng số thô
 *  (vd tồn "1.050" kiểu Việt → 1050, Excel không đọc nhầm thành 1,05);
 *  `data-excel-ignore` bên trong ô bị bỏ (dòng phụ chỉ hiện trên điện thoại…);
 *  phần đang ẩn trên màn bị bỏ; dòng con (khối) cách nhau " · " — không thì
 *  "Aspilet" + "SP000115" dính thành "AspiletSP000115";
 *  nút bị gỡ, trừ nút có `data-excel-keep` (tên thuốc bấm để xem thẻ). */
const noiDungO = (o: Element): string => {
  const giaTri = o.getAttribute("data-excel-value");
  if (giaTri != null) return giaTri;
  const banSao = o.cloneNode(true) as Element;
  // Ghép bản sao ↔ bản gốc theo thứ tự phần tử TRƯỚC khi sửa gì (chèn chữ không đổi thứ tự).
  const goc = Array.from(o.querySelectorAll("*"));
  Array.from(banSao.querySelectorAll("*")).forEach((x, i) => {
    const kieu = getComputedStyle(goc[i]).display;
    if (kieu === "none") x.setAttribute("data-excel-ignore", "");
    else if (/^(block|flex|grid|list-item|table)$/.test(kieu)) x.before(" · ");
    else if (/^inline-(block|flex|grid)$/.test(kieu)) x.before(" ");
  });
  const oGoc = Array.from(o.querySelectorAll("input, select, textarea"));
  banSao.querySelectorAll("input, select, textarea").forEach((nut, i) => {
    const goc = oGoc[i] as HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;
    const chu = goc instanceof HTMLInputElement && (goc.type === "checkbox" || goc.type === "radio")
      ? (goc.checked ? "Có" : "Không")
      : goc instanceof HTMLSelectElement
        ? (goc.selectedOptions[0]?.textContent ?? "")
        : goc.value;
    nut.replaceWith(document.createTextNode(chu));
  });
  banSao.querySelectorAll("[data-excel-ignore]").forEach((x) => x.remove());
  banSao.querySelectorAll("button[data-excel-keep]").forEach((nut) =>
    nut.replaceWith(document.createTextNode(nut.textContent ?? "")));
  banSao.querySelectorAll("button, input, select, textarea").forEach((nut) => nut.remove());
  return gonChu(banSao.textContent ?? "");
};

const soTho = (o: Element): number | undefined => {
  const v = o.getAttribute("data-excel-value");
  return v != null && v.trim() !== "" && Number.isFinite(Number(v)) ? Number(v) : undefined;
};

const docHang = (tr: Element): ODoc[] =>
  Array.from(tr.querySelectorAll(":scope > td, :scope > th"), (o) => ({
    chu: o.hasAttribute("data-excel-ignore") ? "" : noiDungO(o),
    hang: (o as HTMLTableCellElement).rowSpan,
    cot: (o as HTMLTableCellElement).colSpan,
    boQua: o.hasAttribute("data-excel-ignore"),
    so: soTho(o),
  }));

/** Một trang tính từ lưới tiêu đề (MỌI hàng `thead`, đã trải) và lưới thân. Tiêu đề
 *  nhiều tầng (Tuyền 08/12: "Số lượng" gộp trên Đầu · Nhập · Xuất · Cuối, Tên thuốc
 *  gộp dọc hai tầng) ra đúng các hàng ấy với đúng ô gộp — trước đây chỉ đọc hàng cuối,
 *  hàng cuối thiếu ô gộp dọc nên mọi tiêu đề lệch sang trái. Cột giữ / bỏ theo hàng
 *  tiêu đề cuối (ô gộp dọc có mặt ở mọi hàng nó phủ). Ô gộp ngang ở tiêu đề MỘT tầng
 *  cũng thành ô gộp (trước ra "Cột N" ở các cột sau) — giống màn hơn. Chữ ô gộp lấy
 *  theo ô gốc, nên cột đầu nhóm bị bỏ thì chữ vẫn ở cột còn lại. `null` = không tiêu đề. */
export function trangTuLuoi(ten: string, dau: readonly (readonly OLuoi[])[], than: readonly (readonly OLuoi[])[]): TrangTinh | null {
  const cuoi = (dau.at(-1) ?? []).map((o) => o.chu);
  if (!cuoi.some(Boolean)) return null;
  const giu = cotGiu(cuoi, than.map((h) => h.map((o) => o.chu)));
  let thieu = -1; // ô thiếu ở hàng ngắn: mỗi ô một mã riêng, không bị coi là ô gộp
  const cat = (luoi: readonly (readonly OLuoi[])[]) => luoi.map((h) => giu.map((i) => h[i] ?? { chu: "", goc: thieu-- }));
  const dauGiu = cat(dau);
  const dong = cat(than);
  const chuGoc = new Map<number, string>();
  dau.flat().forEach((o) => { if (o.chu && !chuGoc.has(o.goc)) chuGoc.set(o.goc, o.chu); });
  const chu = (o: OLuoi) => chuGoc.get(o.goc) ?? o.chu;
  const chuDau = dauGiu.map((h, r) => h.map((o, c) => (biPhu(dauGiu, r, c) ? ""
    : chu(o) || (dauGiu.some((x) => chu(x[c])) ? "" : `Cột ${giu[c] + 1}`))));
  return {
    ten,
    tieuDeTren: chuDau.slice(0, -1),
    tieuDe: chuDau.at(-1) ?? [],
    dong: giaTriTrang(dong),
    gop: [...vungGop(dauGiu, 0), ...vungGop(dong, dauGiu.length)],
  };
}

function cacBang(container: HTMLElement): TrangTinh[] {
  const bang: TrangTinh[] = [];
  const nguonRieng = container.querySelectorAll("table[data-excel-source]");
  const tatCa = nguonRieng.length ? nguonRieng : container.querySelectorAll("table:not([data-excel-ignore])");
  for (const table of Array.from(tatCa)) {
    // Trải lưới trên MỌI hàng (cả hàng ẩn / bỏ qua — chúng vẫn ăn rowSpan), lọc sau.
    // Cùng một luật cho hàng tiêu đề và hàng thân.
    const docVung = (chon: string, can: (cells: OLuoi[]) => boolean) => {
      const tr = Array.from(table.querySelectorAll(chon));
      return traiLuoiGoc(tr.map(docHang)).filter((cells, i) =>
        !tr[i].hasAttribute("data-excel-ignore") && getComputedStyle(tr[i]).display !== "none" && can(cells));
    };
    const than = docVung("tbody tr", (cells) => cells.some((o) => o.chu));
    const dau = docVung("thead tr", () => true);
    const trang = trangTuLuoi(table.getAttribute("data-excel-ten") ?? "", dau, than);
    if (trang) bang.push(trang);
  }
  for (const list of Array.from(nguonRieng.length ? [] : container.querySelectorAll("ul.rounded-card, ul.space-y-3"))) {
    if (list.closest("table")) continue;
    const items = Array.from(list.querySelectorAll(":scope > li")).map(noiDungO).filter(Boolean);
    if (items.length) bang.push({ ten: "Nội dung", tieuDe: ["Nội dung"], dong: items.map((item) => [item]) });
  }
  // Nhiều bảng → mỗi bảng một trang tính (tab), tên lấy từ `data-excel-ten`.
  return bang.map((b, i) => ({ ...b, ten: b.ten || (bang.length > 1 ? `Bảng ${i + 1}` : "Dữ liệu") }));
}

export function xuatBangDangXem(container: HTMLElement, tenTep: string): boolean {
  const trang = cacBang(container);
  if (!trang.length) return false;
  const blob = new Blob([taoXlsx(trang) as Uint8Array<ArrayBuffer>], {
    type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${tenTep}.xlsx`;
  link.click();
  URL.revokeObjectURL(url);
  return true;
}
