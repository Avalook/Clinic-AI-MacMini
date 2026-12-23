// BẢNG GIÁ — CỘT "TÊN CŨ" VÀ "MÔ TẢ" (Tuyền 18/12/2026: "tên cũ và mô tả cũng có
// một cột trong bảng"). Đầu cột và dòng dùng CÙNG lưới (đủ 8 cột), mỗi dòng vẽ hai
// ô qua `CotTenCuMoTa`; tên cũ / mô tả không còn chen dưới tên dịch vụ (hai chỗ một thứ).

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const doc = (p: string) => readFileSync(new URL(`../app/(dashboard)/cashier/${p}`, import.meta.url), "utf8");
const BANG = doc("DanhMucDichVuPhong.tsx");
const TEN = doc("TenDichVuBangGia.tsx");

test("đầu cột có Tên cũ, Mô tả ngay sau cột Dịch vụ", () => {
  assert.match(BANG, /\["Dịch vụ · nhóm hàng", "Tên cũ", "Mô tả", "Đơn giá",/);
});

test("đầu cột và dòng cùng một lưới 8 cột", () => {
  const luoi = [...BANG.matchAll(/grid-cols-\[(minmax[^\]]+)\]/g)].map((m) => m[1]);
  assert.equal(luoi.length, 2, "đúng hai chỗ: đầu cột + dòng");
  assert.equal(luoi[0], luoi[1], "đầu cột lệch dòng → chữ không thẳng cột");
  assert.equal(luoi[0].split("_").length, 8);
});

test("mỗi dòng vẽ hai ô Tên cũ · Mô tả; dưới tên không còn 'Trước đây'", () => {
  assert.match(BANG, /<CotTenCuMoTa d=\{d\} nhan=\{nhan\} \/>/);
  assert.match(TEN, /export function CotTenCuMoTa/);
  assert.doesNotMatch(TEN, /Trước đây:/);
  // Nhiều tên cũ "A; B" → mỗi tên một dòng; trống thì "—" trên máy rộng, ẩn trên thẻ.
  assert.match(TEN, /split\(";"\)[\s\S]{0,60}filter\(Boolean\)/);
  assert.match(TEN, /"hidden min-w-0 lg:block"/);
});
