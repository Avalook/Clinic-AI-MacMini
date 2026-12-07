export type OExcel = string | number | null | undefined;

const oCsv = (giaTri: OExcel): string => {
  const raw = giaTri == null ? "" : String(giaTri);
  const laSoAm = /^-\d+(?:[.,]\d+)?$/.test(raw);
  const anToan = /^[\s]*[=+@]/.test(raw) || (raw.trimStart().startsWith("-") && !laSoAm) ? `'${raw}` : raw;
  return `"${anToan.replace(/"/g, '""')}"`;
};

export function taoCsvExcel(tieuDe: readonly OExcel[], dong: readonly (readonly OExcel[])[]): string {
  return `﻿${[tieuDe, ...dong].map((hang) => hang.map(oCsv).join(",")).join("\r\n")}`;
}

/** Một ô đã đọc từ bảng: chữ, ô gộp mấy hàng/cột, có bị bỏ không. */
export interface ODoc {
  chu: string;
  hang?: number;
  cot?: number;
  boQua?: boolean;
}

/** Trải bảng có ô gộp (rowSpan/colSpan) thành lưới đều cột: ô gộp nhiều hàng
 *  (tên thuốc gộp cho các lô) lặp lại ở MỌI hàng nó phủ — thiếu bước này các lô
 *  sau bị lệch sang trái một cột và mất tên thuốc. Ô gộp nhiều cột chỉ giữ chữ
 *  ở cột đầu. Ô `boQua` thành rỗng (vẫn giữ chỗ để cột không lệch). */
export function traiLuoi(hang: readonly (readonly ODoc[])[]): string[][] {
  const treo: { con: number; chu: string }[] = [];
  return hang.map((oHang) => {
    const ra: string[] = [];
    let cot = 0;
    const lapTreo = () => {
      while ((treo[cot]?.con ?? 0) > 0) {
        ra[cot] = treo[cot].chu;
        treo[cot].con -= 1;
        cot += 1;
      }
    };
    for (const o of oHang) {
      lapTreo();
      const chu = o.boQua ? "" : o.chu;
      const soHang = Math.max(1, o.hang ?? 1);
      for (let k = 0; k < Math.max(1, o.cot ?? 1); k += 1) {
        ra[cot] = k === 0 ? chu : "";
        if (soHang > 1) treo[cot] = { con: soHang - 1, chu: k === 0 ? chu : "" };
        cot += 1;
      }
    }
    lapTreo();
    return Array.from(ra, (x) => x ?? "");
  });
}

/** Bỏ cột thao tác: tiêu đề trống VÀ không dòng nào có chữ (nút đã bị gỡ). */
export function boCotTrong(tieuDe: string[], dong: string[][]): { tieuDe: string[]; dong: string[][] } {
  const soCot = Math.max(tieuDe.length, ...dong.map((d) => d.length));
  const giu = Array.from({ length: soCot }, (_, i) => i).filter(
    (i) => Boolean(tieuDe[i]) || dong.some((d) => Boolean(d[i])),
  );
  return {
    tieuDe: giu.map((i) => tieuDe[i] || `Cột ${i + 1}`),
    dong: dong.map((d) => giu.map((i) => d[i] ?? "")),
  };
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

const docHang = (tr: Element): ODoc[] =>
  Array.from(tr.querySelectorAll(":scope > td, :scope > th"), (o) => ({
    chu: o.hasAttribute("data-excel-ignore") ? "" : noiDungO(o),
    hang: (o as HTMLTableCellElement).rowSpan,
    cot: (o as HTMLTableCellElement).colSpan,
    boQua: o.hasAttribute("data-excel-ignore"),
  }));

interface BangXuat { ten: string | null; tieuDe: string[]; dong: string[][] }

function cacBang(container: HTMLElement): BangXuat[] {
  const bang: BangXuat[] = [];
  const nguonRieng = container.querySelectorAll("table[data-excel-source]");
  const tatCa = nguonRieng.length ? nguonRieng : container.querySelectorAll("table:not([data-excel-ignore])");
  for (const table of Array.from(tatCa)) {
    const header = Array.from(table.querySelectorAll("thead tr")).at(-1);
    if (!header) continue;
    const [tieuDe = []] = traiLuoi([docHang(header)]);
    if (!tieuDe.some(Boolean)) continue;
    // Trải lưới trên MỌI hàng (cả hàng ẩn / bỏ qua — chúng vẫn ăn rowSpan), lọc sau.
    const tr = Array.from(table.querySelectorAll("tbody tr"));
    const luoi = traiLuoi(tr.map(docHang));
    const dong = luoi.filter((cells, i) =>
      !tr[i].hasAttribute("data-excel-ignore")
      && getComputedStyle(tr[i]).display !== "none"
      && cells.some(Boolean));
    bang.push({ ten: table.getAttribute("data-excel-ten"), ...boCotTrong(tieuDe, dong) });
  }
  for (const list of Array.from(nguonRieng.length ? [] : container.querySelectorAll("ul.rounded-card, ul.space-y-3"))) {
    if (list.closest("table")) continue;
    const items = Array.from(list.querySelectorAll(":scope > li")).map(noiDungO).filter(Boolean);
    if (items.length) bang.push({ ten: null, tieuDe: ["Nội dung"], dong: items.map((item) => [item]) });
  }
  return bang;
}

export function xuatBangDangXem(container: HTMLElement, tenTep: string): boolean {
  const cacDong = cacBang(container);
  if (!cacDong.length) return false;
  const hang: OExcel[][] = [];
  cacDong.forEach((bang, index) => {
    if (index) hang.push([]);
    if (cacDong.length > 1) hang.push([bang.ten ?? `Bảng ${index + 1}`]);
    hang.push(bang.tieuDe, ...bang.dong);
  });
  const [tieuDe = [], ...dong] = hang;
  const blob = new Blob([taoCsvExcel(tieuDe, dong)], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${tenTep}.csv`;
  link.click();
  URL.revokeObjectURL(url);
  return true;
}
