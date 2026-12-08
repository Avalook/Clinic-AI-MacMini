import assert from "node:assert/strict";
import test from "node:test";

import { MA_TIEU_DE_GIUA, cotCanPhai, crc32, maKieu, taoXlsx, tenTrang } from "./xlsx-don-gian.ts";
import { boCotTrong, giaTriTrang, gonChu, traiLuoi, traiLuoiGoc, trangTuLuoi, vungGop } from "./xuat-bang-excel.ts";

const chuXlsx = (du: Uint8Array) => new TextDecoder().decode(du); // zip "stored" → XML đọc thẳng

test("zip: CRC32 chuẩn, tệp bắt đầu bằng chữ ký PK", () => {
  assert.equal(crc32(new TextEncoder().encode("123456789")), 0xcbf43926);
  const du = taoXlsx([{ ten: "A", tieuDe: ["x"], dong: [["y"]] }]);
  assert.deepEqual([...du.slice(0, 4)], [0x50, 0x4b, 0x03, 0x04]);
});

test("thuốc gộp cho các lô → một vùng gộp; hàng thao tác bỏ ở giữa chỉ làm vùng ngắn lại", () => {
  const luoi = traiLuoiGoc([
    [{ chu: "Dermolivo", hang: 4 }, { chu: "2615481" }, { chu: "0", so: 0 }],
    [{ chu: "form", boQua: true }, { chu: "" }],
    [{ chu: "2615482" }, { chu: "80", so: 80 }],
    [{ chu: "030629" }, { chu: "5", so: 5 }],
    [{ chu: "Diane" }, { chu: "M00570" }, { chu: "0", so: 0 }],
  ]).filter((_, i) => i !== 1);
  assert.deepEqual(vungGop(luoi), [{ r1: 1, c1: 0, r2: 3, c2: 0 }]);
  assert.deepEqual(giaTriTrang(luoi), [
    ["Dermolivo", "2615481", 0],
    ["", "2615482", 80],
    ["", "030629", 5],
    ["Diane", "M00570", 0],
  ]);
});

test("cột chỉ toàn số nguyên (STT) ghi số; cột có số 0 đầu giữ chữ cả cột", () => {
  const luoi = traiLuoiGoc([[{ chu: "1" }, { chu: "0641" }], [{ chu: "2" }, { chu: "641" }]]);
  assert.deepEqual(giaTriTrang(luoi), [[1, "0641"], [2, "641"]]);
});

test("xlsx: ô gộp, mã lô dạng chữ, công thức không chạy, nhiều bảng thành nhiều trang", () => {
  const xml = chuXlsx(taoXlsx([
    { ten: "Phiếu nhập đã lưu", tieuDe: ["Mã phiếu", "Mã lô", "SL"],
      dong: [["PN-1", "030629", 70], ["", "=HYPERLINK(\"https://bad\")", -2]], gop: [{ r1: 1, c1: 0, r2: 2, c2: 0 }] },
    { ten: "Phiếu nhập đã lưu", tieuDe: ["x"], dong: [] },
  ]));
  assert.match(xml, /<mergeCell ref="A2:A3"\/>/);
  assert.match(xml, /t="inlineStr"><is><t xml:space="preserve">030629<\/t>/);
  assert.match(xml, new RegExp(`<c r="C3" s="${maKieu(1, true)}"><v>-2</v></c>`));
  assert.doesNotMatch(xml, /<f>/);
  assert.match(xml, /=HYPERLINK\(&quot;https:\/\/bad&quot;\)/);
  assert.match(xml, /<sheet name="Phiếu nhập đã lưu" sheetId="1"/);
  assert.match(xml, /<sheet name="Phiếu nhập đã lưu 2" sheetId="2"/);
});

test("tên trang tính: bỏ ký tự cấm, ≤ 31 ký tự, không trùng", () => {
  const ten = tenTrang(["Lô đang ở kho/quầy", "", "x".repeat(40), "x".repeat(40), "'Kho'", "History"]);
  assert.equal(ten[0], "Lô đang ở kho quầy");
  assert.equal(ten[1], "Bảng 2");
  assert.ok(ten.every((t) => t.length <= 31));
  assert.notEqual(ten[2], ten[3]);
  assert.equal(ten[4], "Kho");
  assert.equal(ten[5], "History 2");
});

test("số lẻ (tồn 1,5 viên) dùng định dạng có phần lẻ, không bị làm tròn thành 2", () => {
  const xml = chuXlsx(taoXlsx([{ ten: "A", tieuDe: ["Tồn"], dong: [[1.5], [1050]] }]));
  assert.match(xml, new RegExp(`<c r="A2" s="${maKieu(2, true)}"><v>1.5</v>`));
  assert.match(xml, new RegExp(`<c r="A3" s="${maKieu(1, true)}"><v>1050</v>`));
  assert.match(xml, /formatCode="#,##0\.###"/);
});

test("căn lề theo CỘT: cột chữ (kể cả mã lô trông như số) căn trái hết, cột số căn phải hết", () => {
  const dong = [["Aspilet", "516841", 0, "—"], ["", "M00570", 200, 3]];
  assert.deepEqual(cotCanPhai(dong, 4), [false, false, true, true]);
  const xml = chuXlsx(taoXlsx([{ ten: "A", tieuDe: ["Thuốc", "Mã lô", "Tồn", "Lệch"], dong }]));
  assert.match(xml, new RegExp(`<c r="B2" s="${maKieu(0, false)}" t="inlineStr"><is><t xml:space="preserve">516841<`));
  assert.match(xml, new RegExp(`<c r="B3" s="${maKieu(0, false)}" t="inlineStr"><is><t xml:space="preserve">M00570<`));
  assert.match(xml, new RegExp(`<c r="C1" s="${maKieu(3, true)}"`), "tiêu đề cột số căn phải theo cột");
  assert.match(xml, new RegExp(`<c r="A1" s="${maKieu(3, false)}"`));
});

test("hàng bỏ ở ĐẦU vùng gộp: chữ của ô gộp chuyển xuống hàng còn lại; hàng ngắn không tạo vùng gộp giả", () => {
  const luoi = traiLuoiGoc([
    [{ chu: "Magnella", hang: 3 }, { chu: "an" }],
    [{ chu: "L1" }],
    [{ chu: "L2" }],
    [{ chu: "X" }],
  ]).filter((_, i) => i !== 0);
  assert.deepEqual(giaTriTrang(luoi), [["Magnella", "L1"], ["", "L2"], ["X"]]);
  assert.deepEqual(vungGop(luoi), [{ r1: 1, c1: 0, r2: 2, c2: 0 }]);
});

test("Ô tên thuốc gộp nhiều lô lặp lại ở mọi lô — các cột sau không lệch", () => {
  const luoi = traiLuoi([
    [{ chu: "Aspilet", hang: 2 }, { chu: "316841" }, { chu: "5/10/2027" }, { chu: "0" }],
    [{ chu: "612481" }, { chu: "2/7/2028" }, { chu: "200" }],
    [{ chu: "Benate", hang: 1 }, { chu: "070626" }, { chu: "7/6/2029" }, { chu: "0" }],
  ]);
  assert.deepEqual(luoi, [
    ["Aspilet", "316841", "5/10/2027", "0"],
    ["Aspilet", "612481", "2/7/2028", "200"],
    ["Benate", "070626", "7/6/2029", "0"],
  ]);
});

test("Ô gộp ở cột giữa (lý do một ô cao bằng các lô) cũng lặp đúng chỗ", () => {
  const luoi = traiLuoi([
    [{ chu: "Valiera", hang: 2 }, { chu: "L1" }, { chu: "Vỡ", hang: 2 }, { chu: "x" }],
    [{ chu: "L2" }, { chu: "y" }],
  ]);
  assert.deepEqual(luoi, [
    ["Valiera", "L1", "Vỡ", "x"],
    ["Valiera", "L2", "Vỡ", "y"],
  ]);
});

test("Hàng bỏ qua vẫn ăn rowSpan (dòng thao tác mở dưới lô); ô gộp cột chỉ giữ chữ ở cột đầu", () => {
  const luoi = traiLuoi([
    [{ chu: "A", hang: 3 }, { chu: "1" }],
    [{ chu: "form", boQua: true }],
    [{ chu: "2" }],
    [{ chu: "Chưa có phiếu", cot: 3 }],
  ]);
  assert.deepEqual(luoi, [["A", "1"], ["A", ""], ["A", "2"], ["Chưa có phiếu", "", ""]]);
});

test("Dòng con trong ô cách nhau ' · ', không thừa dấu ở đầu/cuối hay lặp", () => {
  assert.equal(gonChu(" ·  Aspilet  · SP000115 · Aspilet 80mg ·  "), "Aspilet · SP000115 · Aspilet 80mg");
  assert.equal(gonChu("PRC-ECA-1 ·  · viên"), "PRC-ECA-1 · viên");
  assert.equal(gonChu("Kho · lô 12"), "Kho · lô 12");
});

test("Bỏ cột thao tác trống, giữ cột không tiêu đề nhưng có chữ", () => {
  const kq = boCotTrong(["Thuốc", "", "Tồn", ""], [["A", "", "1", "Đã hoàn tác"], ["B", "", "2", ""]]);
  assert.deepEqual(kq.tieuDe, ["Thuốc", "Tồn", "Cột 4"]);
  assert.deepEqual(kq.dong, [["A", "1", "Đã hoàn tác"], ["B", "2", ""]]);
});

// Báo cáo tổng hợp kho thuốc (Tuyền 08/12): Excel phải giống bảng trên màn — hai tầng
// tiêu đề, "Số lượng" gộp ngang trên các cột số, Tên thuốc / HSD / Lô gộp dọc hai tầng,
// tên thuốc gộp dọc qua các lô. Trước đây chỉ đọc hàng tiêu đề cuối → tiêu đề lệch trái.
const DAU_HAI_TANG = [
  [{ chu: "Tên thuốc", hang: 2 }, { chu: "HSD", hang: 2 }, { chu: "Lô", hang: 2 }, { chu: "Số lượng", cot: 4 }],
  [{ chu: "Đầu" }, { chu: "Nhập" }, { chu: "Xuất quầy" }, { chu: "Cuối" }],
];
const THAN_HAI_LO = [
  [{ chu: "Aspilet · viên", hang: 2 }, { chu: "01/01/2027" }, { chu: "L1" },
    { chu: "0", so: 0 }, { chu: "10", so: 10 }, { chu: "4", so: 4 }, { chu: "6", so: 6 }],
  [{ chu: "01/02/2028" }, { chu: "L2" }, { chu: "1,5", so: 1.5 }, { chu: "0", so: 0 }, { chu: "0", so: 0 }, { chu: "1,5", so: 1.5 }],
];

test("tiêu đề hai tầng: đúng hàng, đúng cột, đúng ô gộp — như bảng trên màn", () => {
  const t = trangTuLuoi("Bảng kho", traiLuoiGoc(DAU_HAI_TANG), traiLuoiGoc(THAN_HAI_LO));
  assert.ok(t);
  assert.deepEqual(t.tieuDeTren, [["Tên thuốc", "HSD", "Lô", "Số lượng", "", "", ""]]);
  assert.deepEqual(t.tieuDe, ["", "", "", "Đầu", "Nhập", "Xuất quầy", "Cuối"]);
  assert.deepEqual(t.dong, [
    ["Aspilet · viên", "01/01/2027", "L1", 0, 10, 4, 6],
    ["", "01/02/2028", "L2", 1.5, 0, 0, 1.5],
  ]);
  assert.deepEqual(t.gop, [
    { r1: 0, c1: 0, r2: 1, c2: 0 }, { r1: 0, c1: 1, r2: 1, c2: 1 }, { r1: 0, c1: 2, r2: 1, c2: 2 },
    { r1: 0, c1: 3, r2: 0, c2: 6 },
    { r1: 2, c1: 0, r2: 3, c2: 0 },
  ]);
  const xml = chuXlsx(taoXlsx([t]));
  for (const v of ["A1:A2", "B1:B2", "C1:C2", "D1:G1", "A3:A4"]) assert.match(xml, new RegExp(`<mergeCell ref="${v}"/>`));
  assert.match(xml, /<pane ySplit="2" topLeftCell="A3"/, "cố định cả hai hàng tiêu đề");
  assert.match(xml, new RegExp(`<c r="D1" s="${MA_TIEU_DE_GIUA}" t="inlineStr"><is><t xml:space="preserve">Số lượng<`));
  assert.match(xml, new RegExp(`<c r="D2" s="${maKieu(3, true)}" t="inlineStr"><is><t xml:space="preserve">Đầu<`));
  assert.match(xml, new RegExp(`<c r="A2" s="${maKieu(3, false)}"/>`), "ô bị phủ của Tên thuốc vẫn kiểu tiêu đề, rỗng");
  assert.match(xml, /horizontal="center"/);
});

test("tiêu đề một tầng không đổi: không hàng trên, cột thao tác trống vẫn bỏ, cột không tên thành 'Cột N'", () => {
  const t = trangTuLuoi(
    "",
    traiLuoiGoc([[{ chu: "Thuốc" }, { chu: "" }, { chu: "Tồn" }, { chu: "" }]]),
    traiLuoiGoc([[{ chu: "A" }, { chu: "" }, { chu: "1" }, { chu: "Đã hoàn tác" }]]),
  );
  assert.ok(t);
  assert.deepEqual(t.tieuDeTren, []);
  assert.deepEqual(t.tieuDe, ["Thuốc", "Tồn", "Cột 4"]);
  assert.match(chuXlsx(taoXlsx([t])), /<pane ySplit="1" topLeftCell="A2"/);
  assert.equal(trangTuLuoi("", traiLuoiGoc([[{ chu: "" }]]), []), null, "bảng không tiêu đề → bỏ");
});

test("tiêu đề MỘT tầng có ô gộp ngang: ra ô gộp (giống màn), không còn 'Cột N' ở cột sau", () => {
  const t = trangTuLuoi(
    "",
    traiLuoiGoc([[{ chu: "Thuốc" }, { chu: "Tồn", cot: 2 }]]),
    traiLuoiGoc([[{ chu: "A" }, { chu: "1" }, { chu: "viên" }]]),
  );
  assert.ok(t);
  assert.deepEqual(t.tieuDe, ["Thuốc", "Tồn", ""]);
  assert.deepEqual(t.gop, [{ r1: 0, c1: 1, r2: 0, c2: 2 }]);
});

test("cột đầu của nhóm gộp ngang bị bỏ (cột thao tác trống): chữ nhóm chuyển sang cột còn lại", () => {
  const t = trangTuLuoi(
    "",
    traiLuoiGoc([
      [{ chu: "Thuốc", hang: 2 }, { chu: "Số lượng", cot: 3 }],
      [{ chu: "" }, { chu: "Đầu" }, { chu: "Cuối" }],
    ]),
    traiLuoiGoc([[{ chu: "A" }, { chu: "" }, { chu: "1" }, { chu: "2" }]]),
  );
  assert.ok(t);
  assert.deepEqual(t.tieuDeTren, [["Thuốc", "Số lượng", ""]]);
  assert.deepEqual(t.tieuDe, ["", "Đầu", "Cuối"]);
  assert.deepEqual(t.gop?.slice(0, 2), [{ r1: 0, c1: 0, r2: 1, c2: 0 }, { r1: 0, c1: 1, r2: 0, c2: 2 }]);
});
