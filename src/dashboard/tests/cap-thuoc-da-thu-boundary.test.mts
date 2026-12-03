import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

// Cấp thuốc (Tuyền 03/12/2026): phiếu thu tiền thuốc — khách cũ theo đơn và khách
// mới mua lẻ — cùng ba nút Huỷ đơn / In / Thu; đã thu thì hiện to số tiền, nút In
// hoá đơn thuốc và lối sang Thu ngân thuốc; lượt giao đủ là "xong" theo cờ máy chủ.

const doc = (p: string) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");
const banLe = doc("app/(dashboard)/pharmacy/BanLeThu.tsx");
const khoi = doc("app/(dashboard)/pharmacy/KhoiDaThuThuoc.tsx");
const board = doc("app/(dashboard)/pharmacy/PharmacyBoard.tsx");

test("phiếu thu thuốc bật huyIn cho cả đơn khám lẫn bán lẻ (không rẽ theo kham)", () => {
  const nhom = banLe.slice(banLe.indexOf("<NhomThu"));
  assert.match(nhom, /\bhuyIn\b/);
  assert.doesNotMatch(nhom.slice(0, 400), /huyIn=\{!kham\}|huyIn=\{kham/);
});

test("đã thu: dùng KhoiDaThuThuoc với số tiền máy chủ trả", () => {
  assert.match(banLe, /doc\.da_thu && doc\.da_thu_chi_tiet \? \(\s*<KhoiDaThuThuoc/);
  assert.match(khoi, /\/print\/hoa-don-thuoc\/\$\{visitId\}/);
  assert.match(khoi, /href="\/thu-ngan\/thuoc\/lich-su"/);
  assert.match(khoi, /text-title font-semibold/);
});

test("có phiếu thu thì thẻ từng dòng ẩn, chỉ còn dòng phiếu thu không làm thay được (Tuyền 03/12)", () => {
  const bt = doc("app/(dashboard)/pharmacy/ban-thuoc.ts");
  assert.match(bt, /export const canTheDong = /);
  assert.match(bt, /d\.drug_catalog_id === null \|\|/);
  assert.match(bt, /!d\.xong && \(l\.giai_doan === "DA_THU"/);
  // Không có phiếu thu (vai chỉ cấp thuốc) thì vẫn đủ thẻ như cũ.
  assert.match(board, /phieuThu\(luot, man\) === null \|\| moDong === luot\.visit_id \|\| canTheDong\(luot, d\)/);
  assert.match(board, /Xem từng dòng thuốc \(/);
});

test("lượt xong khi mọi dòng có cờ xong của máy chủ (đã chốt hoặc giao đủ)", () => {
  assert.match(board, /l\.dong\.every\(\(d\) => d\.xong\)/);
  assert.doesNotMatch(board, /every\(\(d\) => d\.closed\)/);
});

test("phiếu thu có Huỷ đơn thì ẩn 'Khách không mua đơn này', giữ 'Mở lại cả đơn' (Tuyền 03/12)", () => {
  const k = doc("app/(dashboard)/pharmacy/KhachKhongLayCaDon.tsx");
  assert.match(k, /const hienKhongLay = luot\.khong_lay_ca_don && !coPhieuThu;/);
  assert.match(k, /\{hienKhongLay \? \(/);
  assert.match(k, /\{luot\.mo_lai_ca_don \? \(/);
  // Một điều kiện "có phiếu thu" cho cả khung thu lẫn ẩn nút cũ — không lệch nhau.
  assert.match(board, /coPhieuThu=\{phieuThu\(luot, man\) !== null\}/);
  assert.match(board, /phieuThu\(luot, man\) === "ban-le"/);
  assert.match(board, /phieuThu\(luot, man\) === "kham"/);
});
