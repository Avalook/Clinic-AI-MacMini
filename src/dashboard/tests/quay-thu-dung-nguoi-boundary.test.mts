// Quầy thu: khách đang mở rời hàng chờ vì MÁY KHÁC vừa thu thì khung không nhảy
// sang khách khác (dựng lại 24/12/2026: bấm "Tạo bill" ghi thu nhầm người).
// Tự mình thu xong thì vẫn sang khách kế như trước.
//
// Chạy CHÍNH đoạn chọn khách của màn với dữ liệu giả, không chỉ soi chữ.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const man = readFileSync(
  new URL("../app/(dashboard)/thu-ngan/QuayThuNgan.tsx", import.meta.url),
  "utf8",
);

const AN = { visit_id: "an" };
const BINH = { visit_id: "binh" };
const CHI = { visit_id: "chi" };

/** Một lượt vẽ: khách trên khung, có câu "không có trong danh sách" không, ghim ai. */
function ve(chonVisit: string | null, conCho: { visit_id: string }[], vuaThuAi?: string) {
  const doan = man.match(/const tuThuXong =[\s\S]*?(?=\n\n {2}const daThuChoPhong)/)?.[0];
  assert.ok(doan, "không thấy đoạn chọn khách");
  let ghim = chonVisit;
  const kq = new Function(
    "chonVisit", "conCho", "vuaThu", "setChonVisit",
    `${doan}\nreturn { dangXem, khachRoiQuay };`,
  )(chonVisit, conCho, vuaThuAi ? { visitId: vuaThuAi } : null, (v: string) => (ghim = v)) as {
    dangXem: { visit_id: string } | null;
    khachRoiQuay: boolean;
  };
  return { khach: kq.dangXem?.visit_id ?? null, nhac: kq.khachRoiQuay, ghim };
}

test("mở quầy: hiện người đầu hàng chờ và ghim luôn người ấy", () => {
  assert.deepEqual(ve(null, [AN, BINH]), { khach: "an", nhac: false, ghim: "an" });
});

test("máy khác thu khách đang mở: khung trống, có câu nhắc, không nhảy", () => {
  assert.deepEqual(ve("chi", [AN, BINH]), { khach: null, nhac: true, ghim: "chi" });
  // Vừa thu xong An không phải cớ để nhảy khi Chi rời hàng chờ.
  assert.equal(ve("chi", [BINH], "an").khach, null);
});

test("liên kết ?luot= của khách không có ở quầy: không chọn thay người khác", () => {
  assert.deepEqual(ve("khach-la", [AN]), { khach: null, nhac: true, ghim: "khach-la" });
});

test("tự thu xong: sang khách kế và ghim khách kế; hết hàng chờ thì không nhắc", () => {
  assert.deepEqual(ve("binh", [AN, CHI], "binh"), { khach: "an", nhac: false, ghim: "an" });
  assert.deepEqual(ve("binh", [], "binh"), { khach: null, nhac: false, ghim: "binh" });
});

test("vừa thu mà lượt còn khoản khác thì ở lại đúng khách ấy", () => {
  assert.equal(ve("binh", [AN, BINH], "binh").khach, "binh");
});
