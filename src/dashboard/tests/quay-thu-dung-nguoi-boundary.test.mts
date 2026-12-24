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

/** Khách mà lượt vẽ gần nhất đòi khoá khung (máy vừa tự mở). */
let khoa: string | null = null;
/** Dấu "vừa thu" mà lượt vẽ gần nhất để lại cho lượt vẽ sau. */
let nho: object | null = null;

/** Một lượt vẽ: khách trên khung, có câu "không có trong danh sách" không, ghim ai. */
function ve(chonVisit: string | null, conCho: { visit_id: string }[], vuaThuAi?: string | object) {
  const doan = man.match(/const tuThuXong =[\s\S]*?(?=\n\n {2}const daThuChoPhong)/)?.[0];
  assert.ok(doan, "không thấy đoạn chọn khách");
  let ghim = chonVisit;
  khoa = null;
  const kq = new Function(
    "chonVisit", "conCho", "vuaThu", "setChonVisit", "setVuaSang", "setVuaThu",
    `${doan}\nreturn { dangXem, khachRoiQuay };`,
  )(
    chonVisit,
    conCho,
    (nho = typeof vuaThuAi === "string" ? { visitId: vuaThuAi } : (vuaThuAi ?? null)),
    (v: string) => (ghim = v),
    (v: string) => (khoa = v),
    (v: object) => (nho = v),
  ) as {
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

test("thu thiếu, máy khác thu nốt: khung trống có câu nhắc, không nhảy khách kế", () => {
  // Quầy này thu một phần của Chi: Chi còn trong hàng chờ, khung ở lại Chi.
  assert.equal(ve("chi", [AN, CHI], { visitId: "chi", ten: "Chi", cau: "Đã thu 100.000đ" }).khach, "chi");
  // Câu báo và các nút dưới câu ấy vẫn còn của Chi.
  assert.deepEqual({ ...nho, conLai: 0 }, { visitId: "chi", ten: "Chi", cau: "Đã thu 100.000đ", conLai: 0 });
  // Máy khác thu nốt: Chi rời hàng chờ.
  assert.deepEqual(ve("chi", [AN], nho ?? undefined), { khach: null, nhac: true, ghim: "chi" });
  assert.equal(khoa, null);
});

test("thu thiếu rồi chính quầy này thu nốt: vẫn sang khách kế", () => {
  ve("chi", [AN, CHI], "chi");
  assert.equal(ve("chi", [AN], "chi").khach, "an"); // lần thu sau đặt dấu mới
});

test("bấm \"Tạo bill\" hai nhịp: khung của khách máy TỰ mở bị khoá khoảng 1 giây", () => {
  ve("binh", [AN, CHI], "binh");
  assert.equal(khoa, "an");
  // Người bấm tự chọn, hay mở quầy lần đầu: không khoá.
  ve("chi", [AN, CHI], "binh");
  assert.equal(khoa, null);
  ve(null, [AN, CHI]);
  assert.equal(khoa, null);
  assert.match(man, /inert=\{vuaSang === l\.visit_id\}/);
  assert.match(man, /setTimeout\(\(\) => setVuaSang\(null\), 1000\)/);
});

test("khung trống: chỉ nhắc đổi cơ sở khi mở từ liên kết mà quầy không có khách ấy", () => {
  assert.match(man, /chonVisit === luotTuUrl && !ds\.some\(\(l\) => l\.visit_id === chonVisit\)/);
  assert.match(man, /Khách vừa mở không còn khoản nào chờ thu ở quầy này — chọn khách khác ở dưới/);
  assert.match(man, /Đã ghi hoàn tiền thừa/);
});
