// Kiểm kê trình bày lại (Tuyền 09/12/2026): hai ô ĐẦU / CUỐI NGÀY dễ hiểu lầm → câu
// "Lần kiểm kê gần nhất" + "Lần kiểm hôm nay: N lần kiểm" + hàng chip các lần; bảng đếm
// có chip lọc, ghi chú từng ô, chỉ số KHÁC số chép mới có màu (vàng). Màn chỉ vẽ cờ máy chủ.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const doc = (p: string) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");
const INV = "app/(dashboard)/pharmacy/inventory";
const boChu = (s: string) => s.replace(/\/\/.*|\/\*[\s\S]*?\*\//g, "");

test("các lần trong ngày là hàng chip; ★ theo cờ máy chủ; nhắc thành câu", () => {
  const kiem = doc(`${INV}/KiemKeCa.tsx`);
  const lan = boChu(doc(`${INV}/DanhSachLan.tsx`));
  assert.match(lan, /<ChipLoc\s+nhan="Các lần kiểm kê trong ngày"/);
  assert.doesNotMatch(lan, /<OChon/); // ô thả xuống "Xem lần" đã bỏ
  assert.match(lan, /p\.la_cuoi_ngay\) \? "★ báo cáo"/);
  assert.match(lan, /"Chưa có lần kiểm nào"/);
  assert.match(kiem, /"Lần kiểm hôm nay"/);
});

test("ô số đếm: màu theo `chep_chua_dem` / `chep_khac` máy chủ — không đỏ, không tự so số", () => {
  const dc = boChu(doc(`${INV}/DauCuoiNgay.tsx`));
  // 09/12 lỗi "đã sửa: 11 → 11": màn coi mọi ô đã gõ lại là đã sửa.
  assert.match(dc, /if \(s\.chep_khac\)/);
  assert.doesNotMatch(dc, /border-danger|text-danger|đã sửa:/);
  assert.doesNotMatch(dc, /s\.dem\s*[!=]==?\s*s\.chep_goc|s\.chep_goc\s*[!=]==?\s*s\.dem/);
});

test("chip lọc Chưa đếm / Khác số chép theo cờ máy chủ; lọc tính lại nhóm thuốc", () => {
  const kiem = doc(`${INV}/KiemKeCa.tsx`);
  const dk = doc(`${INV}/dong-kiem-ca.ts`);
  assert.match(kiem, /const hangHien = locDong\(hang,/);
  assert.match(kiem, /trangDem\(phieu\?\.dong \?\? \[\], d, nhap\[d\.khoa\]\)/);
  assert.match(dk, /s\?\.chep_chua_dem\) return "chua"/);
  assert.match(dk, /s\?\.chep_khac \? "khac"/);
  assert.match(dk, /nhomLai\(hang\.filter\(giu\)\)/);
  // Bỏ nút "Lưu số đếm" (tự lưu khi gõ) — Chốt vẫn xả qua `luu()`.
  assert.doesNotMatch(kiem, />\s*Lưu số đếm\s*</);
});

test("bấm staging 09/12: lần đếm dở chốt sang hôm sau ghi rõ ngày chốt; bỏ chữ cũ / nút thừa", () => {
  const kiem = doc(`${INV}/KiemKeCa.tsx`);
  const dc = doc(`${INV}/DauCuoiNgay.tsx`);
  // "11:56 ngày 8/12" (giờ chốt 9/12 ghép ngày của lần) → "ngày 8/12 (chốt 11:56 ngày 9/12)".
  assert.match(dc, /\(chốt \$\{gioVn\(luc\)\} ngày \$\{ngayVn\(ngayChot\)\}\)/);
  assert.match(dc, /tenGanNhat\(nhac\.dau_ngay, nhac\.dau_ngay_luc\)/);
  assert.match(doc(`${INV}/DanhSachLan.tsx`), /ngayChot === g\.ngay \?/);
  // Không còn tô xanh → câu báo chép không nói "Ô xanh".
  assert.doesNotMatch(kiem, /Ô xanh/);
  // Lần đang đếm đã mở bên dưới thì không hiện nút "Tiếp tục lần đang đếm".
  assert.match(kiem, /!\(coNhap && phieu\?\.trang_thai === "NHAP"\)/);
});

test("nút chép nói rõ chép từ lần nào (máy chủ `nhac.nguon_chep_*`)", () => {
  const kiem = doc(`${INV}/KiemKeCa.tsx`);
  assert.match(doc(`${INV}/DauCuoiNgay.tsx`), /nhac\?\.nguon_chep_luc/);
  assert.match(doc(`${INV}/kiem-ca-kieu.ts`), /nguon_chep_ngay: string \| null/);
  assert.match(kiem, /Kiểm kê, chép sẵn số \{nguonChep\}/);
  assert.match(kiem, /`Chép số lần chốt \$\{nguonChep\}`/);
  // "Kiểm kê, chép sẵn số" mở lần rồi chép lần chốt gần nhất (không nguon_id).
  assert.match(kiem, /: `\$\{URL_GOC\}\/\$\{p\.id\}\/chep-lan-gan-nhat`/);
});
