import assert from "node:assert/strict";
import test from "node:test";

import { boCotTrong, gonChu, taoCsvExcel, traiLuoi } from "./xuat-bang-excel.ts";

test("CSV Excel giữ dấu tiếng Việt và quote dấu phẩy, dấu ngoặc kép, xuống dòng", () => {
  const csv = taoCsvExcel(["Tên vật tư", "Ghi chú"], [["Găng tay", 'hộp, size "M"\nkiểm']]);
  assert.ok(csv.startsWith("﻿"));
  assert.equal(csv, '﻿"Tên vật tư","Ghi chú"\r\n"Găng tay","hộp, size ""M""\nkiểm"');
});

test("CSV ngăn công thức chạy khi mở trong Excel nhưng giữ số âm", () => {
  const csv = taoCsvExcel(["Mã", "Lệch"], [["=HYPERLINK(\"https://bad\")", -2], ["-SUM(A1:A2)", 0], ["  =1+1", 1]]);
  assert.match(csv, /'=HYPERLINK/);
  assert.match(csv, /"-2"/);
  assert.match(csv, /'-SUM/);
  assert.match(csv, /'  =1\+1/);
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
