/** Ghi tệp .xlsx tối giản ngay trên trình duyệt — không thư viện ngoài.
 *  Vì sao không CSV nữa (Tuyền 07/12/2026): CSV không gộp ô (thuốc → các lô, phiếu →
 *  các dòng thuốc), không căn lề, Excel/Numbers đổi mã lô "030629" thành số 30629, và
 *  tệp nhiều bảng mở trên Numbers vỡ cột (dòng đầu "Bảng 1" không có dấu phẩy → Numbers
 *  đoán sai dấu phân cách). Ô chữ ghi dạng chuỗi (inlineStr) nên công thức không chạy. */

export type GiaTriO = string | number;

/** Vùng gộp, toạ độ 0-gốc tính cả mọi dòng tiêu đề (dòng 0 = tiêu đề trên cùng). */
export interface VungGop { r1: number; c1: number; r2: number; c2: number }

export interface TrangTinh {
  ten: string;
  /** Các hàng tiêu đề nằm TRÊN `tieuDe` (tiêu đề nhiều tầng, vd "Số lượng" gộp ngang). */
  tieuDeTren?: readonly (readonly string[])[];
  tieuDe: readonly string[];
  dong: readonly (readonly GiaTriO[])[];
  gop?: readonly VungGop[];
}

const BANG_CRC = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n += 1) {
    let c = n;
    for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

export function crc32(du: Uint8Array): number {
  let c = 0xffffffff;
  for (const b of du) c = BANG_CRC[(c ^ b) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

/** Gói zip "stored" (không nén) — đủ cho vài trăm KB, mọi trình đọc xlsx đều mở. */
export function goiZip(tep: readonly { ten: string; du: Uint8Array }[]): Uint8Array {
  const ma = new TextEncoder();
  const phan: Uint8Array[] = [];
  const muc: Uint8Array[] = [];
  let viTri = 0;
  for (const { ten, du } of tep) {
    const tenB = ma.encode(ten);
    const crc = crc32(du);
    const dau = new DataView(new ArrayBuffer(30));
    // Ngày DOS 1980-01-01 (0x21): ngày 0 không hợp lệ, vài trình đọc kêu.
    [[0, 0x04034b50, 4], [4, 20, 2], [12, 0x21, 2], [14, crc, 4], [18, du.length, 4], [22, du.length, 4],
      [26, tenB.length, 2]].forEach(([o, v, n]) => (n === 4 ? dau.setUint32(o, v, true) : dau.setUint16(o, v, true)));
    const tt = new DataView(new ArrayBuffer(46));
    [[0, 0x02014b50, 4], [4, 20, 2], [6, 20, 2], [14, 0x21, 2], [16, crc, 4], [20, du.length, 4], [24, du.length, 4],
      [28, tenB.length, 2], [42, viTri, 4]].forEach(([o, v, n]) => (n === 4 ? tt.setUint32(o, v, true) : tt.setUint16(o, v, true)));
    phan.push(new Uint8Array(dau.buffer), tenB, du);
    muc.push(new Uint8Array(tt.buffer), tenB);
    viTri += 30 + tenB.length + du.length;
  }
  const coMuc = muc.reduce((s, m) => s + m.length, 0);
  const cuoi = new DataView(new ArrayBuffer(22));
  cuoi.setUint32(0, 0x06054b50, true);
  cuoi.setUint16(8, tep.length, true);
  cuoi.setUint16(10, tep.length, true);
  cuoi.setUint32(12, coMuc, true);
  cuoi.setUint32(16, viTri, true);
  const tatCa = [...phan, ...muc, new Uint8Array(cuoi.buffer)];
  const ra = new Uint8Array(tatCa.reduce((s, m) => s + m.length, 0));
  let o = 0;
  for (const m of tatCa) { ra.set(m, o); o += m.length; }
  return ra;
}

const xml = (s: string) => s.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, "")
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

export const tenCot = (c: number): string => {
  let s = "";
  for (let n = c + 1; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + ((n - 1) % 26)) + s;
  return s;
};

// Căn lề theo CỘT, không theo ô (Tuyền 07/12): cột toàn số căn phải, cột còn lại căn
// trái — kể cả ô trông như số trong cột chữ (mã lô "300628" cạnh "M00570"). Trước đó
// Excel/Numbers tự căn theo từng ô nên cột Mã lô lởm chởm trái/phải.
// Loại ô: 0 chữ, 1 số nguyên "#,##0", 2 số lẻ "#,##0.###" (tồn 1,5 viên khi khai đơn vị con
// — "#,##0" sẽ hiện thành 2), 3 tiêu đề. Mã kiểu = loai * 2 + (phải ? 1 : 0) + 1.
const LOAI = [
  { fmt: 0, font: 0, fill: 0 }, { fmt: 3, font: 0, fill: 0 }, { fmt: 164, font: 0, fill: 0 }, { fmt: 0, font: 1, fill: 2 },
];
const xf = (l: (typeof LOAI)[number], can: string) =>
  `<xf numFmtId="${l.fmt}" fontId="${l.font}" fillId="${l.fill}" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="${can}" vertical="center"${l.font ? ' wrapText="1"' : ""}/></xf>`;
// Kiểu cuối: tiêu đề căn GIỮA — cho ô tiêu đề gộp ngang ("Số lượng" trên các cột số),
// như trên màn; căn phải theo cột số thì chữ dồn về mép phải vùng gộp.
const XF = [...LOAI.flatMap((l) => ["left", "right"].map((can) => xf(l, can))), xf(LOAI[3], "center")];
export const MA_TIEU_DE_GIUA = XF.length;
const KIEU = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.###"/></numFmts>
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFE7E6E6"/></patternFill></fill></fills>
<borders count="2"><border/><border><left style="thin"/><right style="thin"/><top style="thin"/><bottom style="thin"/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="${XF.length + 1}"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>${XF.join("")}</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`;

export const maKieu = (loai: 0 | 1 | 2 | 3, phai: boolean) => loai * 2 + (phai ? 1 : 0) + 1;

const oXml = (r: number, c: number, v: GiaTriO | undefined, tieuDe: boolean, phai: boolean, giua = false): string => {
  const ref = `${tenCot(c)}${r + 1}`;
  if (typeof v === "number" && Number.isFinite(v)) {
    return `<c r="${ref}" s="${maKieu(Number.isInteger(v) ? 1 : 2, phai)}"><v>${v}</v></c>`;
  }
  const s = tieuDe && giua ? MA_TIEU_DE_GIUA : maKieu(tieuDe ? 3 : 0, phai);
  return v ? `<c r="${ref}" s="${s}" t="inlineStr"><is><t xml:space="preserve">${xml(String(v))}</t></is></c>` : `<c r="${ref}" s="${s}"/>`;
};

/** Cột căn phải khi mọi ô có giá trị trong thân bảng đều là số ("—" = trống, không tính). */
export function cotCanPhai(dong: readonly (readonly GiaTriO[])[], soCot: number): boolean[] {
  return Array.from({ length: soCot }, (_, c) => {
    const co = dong.map((h) => h[c]).filter((v) => v !== "" && v != null && v !== "—" && v !== "-");
    return co.length > 0 && co.every((v) => typeof v === "number");
  });
}

function trangXml(t: TrangTinh): string {
  const tren = t.tieuDeTren ?? [];
  const soDau = tren.length + 1;
  const hang = [...tren, t.tieuDe, ...t.dong];
  // reduce, không spread: bảng rất dài spread vào Math.max sẽ tràn stack.
  const soCot = hang.reduce((m, h) => Math.max(m, h.length), 1);
  const rong = Array.from({ length: soCot }, (_, c) =>
    Math.min(60, hang.reduce((m, h) => Math.max(m, String(h[c] ?? "").length + 2), 6)));
  const cols = rong.map((w, c) => `<col min="${c + 1}" max="${c + 1}" width="${w}" customWidth="1"/>`).join("");
  const phai = cotCanPhai(t.dong, soCot);
  const giua = new Set((t.gop ?? []).filter((g) => g.r1 < soDau && g.c2 > g.c1).map((g) => `${g.r1}:${g.c1}`));
  const rows = hang.map((h, r) => `<row r="${r + 1}">${Array.from({ length: soCot }, (_, c) =>
    oXml(r, c, h[c], r < soDau, phai[c], giua.has(`${r}:${c}`))).join("")}</row>`).join("");
  const gop = (t.gop ?? []).map((g) => `<mergeCell ref="${tenCot(g.c1)}${g.r1 + 1}:${tenCot(g.c2)}${g.r2 + 1}"/>`);
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="${soDau}" topLeftCell="A${soDau + 1}" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>${cols}</cols><sheetData>${rows}</sheetData>${gop.length ? `<mergeCells count="${gop.length}">${gop.join("")}</mergeCells>` : ""}</worksheet>`;
}

/** Tên trang tính: ≤ 31 ký tự, không []:*?/\, không nháy ' ở đầu/cuối, không "History"
 *  (tên dành riêng), không trùng — sai một điều Excel báo "tệp hỏng". */
export function tenTrang(ten: readonly string[]): string[] {
  const daDung = new Set<string>(["history"]);
  return ten.map((t, i) => {
    const sach = t.replace(/[[\]:*?/\\]/g, " ").trim().replace(/^'+|'+$/g, "").trim();
    const goc = (sach || `Bảng ${i + 1}`).slice(0, 31);
    let s = goc;
    for (let k = 2; daDung.has(s.toLowerCase()); k += 1) s = `${goc.slice(0, 31 - String(k).length - 1)} ${k}`;
    daDung.add(s.toLowerCase());
    return s;
  });
}

export function taoXlsx(trang: readonly TrangTinh[]): Uint8Array {
  const ma = new TextEncoder();
  const ten = tenTrang(trang.map((t) => t.ten));
  const NS = "http://schemas.openxmlformats.org";
  const tep: { ten: string; du: string }[] = [
    { ten: "[Content_Types].xml", du: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="${NS}/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>${trang.map((_, i) => `<Override PartName="/xl/worksheets/sheet${i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>`).join("")}</Types>` },
    { ten: "_rels/.rels", du: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="${NS}/package/2006/relationships"><Relationship Id="rId1" Type="${NS}/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>` },
    { ten: "xl/workbook.xml", du: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="${NS}/spreadsheetml/2006/main" xmlns:r="${NS}/officeDocument/2006/relationships"><sheets>${ten.map((t, i) => `<sheet name="${xml(t)}" sheetId="${i + 1}" r:id="rId${i + 1}"/>`).join("")}</sheets></workbook>` },
    { ten: "xl/_rels/workbook.xml.rels", du: `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="${NS}/package/2006/relationships">${trang.map((_, i) => `<Relationship Id="rId${i + 1}" Type="${NS}/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet${i + 1}.xml"/>`).join("")}<Relationship Id="rId${trang.length + 1}" Type="${NS}/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>` },
    { ten: "xl/styles.xml", du: KIEU },
    ...trang.map((t, i) => ({ ten: `xl/worksheets/sheet${i + 1}.xml`, du: trangXml(t) })),
  ];
  return goiZip(tep.map((t) => ({ ten: t.ten, du: ma.encode(t.du) })));
}
