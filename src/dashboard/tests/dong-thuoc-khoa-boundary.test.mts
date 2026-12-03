// Hàm thuần của dòng thuốc khoá vì hết hàng (`lib/dong-thuoc-khoa.ts`, 30/11/2026) —
// CHẠY hàm, không đọc mã nguồn. Màn chỉ chép cờ máy chủ: `khoa`, `ly_do_khoa`,
// `sua_so_mo_khoa` ("Chỉ còn N" → hạ số mở được; hết hẳn / thiếu đơn vị → không).
import assert from "node:assert/strict";
import test from "node:test";

import { khoaOSo, lyDoKhoaTheoDong, type DongCoKhoa } from "../lib/dong-thuoc-khoa.ts";

const dong = (id: string, them: Partial<DongCoKhoa> = {}): DongCoKhoa => ({
  source_id: id,
  ten: `Thuốc ${id}`,
  so_luong: 1,
  don_vi: "hộp",
  don_gia: 1000,
  thanh_tien: 1000,
  ben_thu: "CLINIC",
  van_de: null,
  ...them,
});

test("lyDoKhoaTheoDong: chỉ dòng khoá có lý do, chép đúng cờ sửa số", () => {
  const ra = lyDoKhoaTheoDong([
    dong("a"),
    dong("b", { khoa: true, ly_do_khoa: "Hết ở quầy và kho — không thu", thanh_tien: null, het_hang: true }),
    dong("c", { khoa: true, ly_do_khoa: "Chỉ còn 2 hộp — sửa số lượng còn 2 hộp để thu", sua_so_mo_khoa: true }),
    dong("d", { khoa: true, ly_do_khoa: null }), // khoá mà máy chủ không nói lý do: không bịa
    dong("e", { khoa: false, ly_do_khoa: "câu thừa" }),
  ]);
  assert.deepEqual(ra, {
    b: { lyDo: "Hết ở quầy và kho — không thu", suaSoMoKhoa: false, hetHang: true },
    c: { lyDo: "Chỉ còn 2 hộp — sửa số lượng còn 2 hộp để thu", suaSoMoKhoa: true, hetHang: false },
  });
});

test("lyDoKhoaTheoDong: 'hết hàng' chỉ theo CỜ máy chủ, không suy từ chữ lý do (03/12)", () => {
  // Cùng câu "Hết ở quầy và kho" mà máy chủ không gắn `het_hang` → không coi là hết.
  const ra = lyDoKhoaTheoDong([dong("x", { khoa: true, ly_do_khoa: "Hết ở quầy và kho — không thu" })]);
  assert.equal(ra.x.hetHang, false);
});

test("lyDoKhoaTheoDong: không có hoá đơn / dòng dịch vụ (không có cờ) → rỗng", () => {
  assert.deepEqual(lyDoKhoaTheoDong(undefined), {});
  assert.deepEqual(lyDoKhoaTheoDong([dong("dv")]), {});
});

test("khoaOSo: khoá ô số khi dòng khoá mà sửa số không mở được; còn lại để mở", () => {
  assert.equal(khoaOSo(undefined), false, "dòng không khoá: ô số mở");
  assert.equal(khoaOSo({ lyDo: "Hết ở quầy và kho — không thu", suaSoMoKhoa: false, hetHang: true }), true);
  assert.equal(khoaOSo({ lyDo: "Chỉ còn 2 hộp — …", suaSoMoKhoa: true, hetHang: false }), false, "Chỉ còn N: sửa số là cách mở");
});
