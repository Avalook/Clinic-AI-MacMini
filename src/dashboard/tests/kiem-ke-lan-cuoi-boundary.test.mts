// Kiểm kê (Tuyền 08/12/2026): kiểm bao nhiêu lần cũng được, mỗi lần một lần kiểm có lý
// do; lần chốt sau cùng là ★ — số báo cáo. Màn chỉ vẽ cờ máy chủ.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const doc = (p: string) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");
const INV = "app/(dashboard)/pharmacy/inventory";

test("đầu màn (09/12): Ngày + lần gần nhất · Lần kiểm hôm nay + chip · nút Kiểm kê / Kiểm kê lại", () => {
  const kiem = doc(`${INV}/KiemKeCa.tsx`);
  const hang = /aria-label="Kiểm kê trong ngày"[\s\S]*?<\/section>/.exec(kiem)?.[0] ?? "";
  assert.match(hang, /<DauCuoiNgay [\s\S]*<DanhSachLan [\s\S]*Kiểm kê lại/);
  // Ngày đã qua: chỉ xem — không nút kiểm (máy chủ chỉ mở lần cho hôm nay), có "Về hôm nay".
  // Tuyền 09/12: lần đếm dở của ngày cũ bị bỏ — ngày cũ không bao giờ có nút kiểm.
  assert.match(hang, /ghiDuoc && homNay && /);
  assert.doesNotMatch(hang, /homNay \|\| coNhap|nhap_ngay_cu/);
  assert.match(doc(`${INV}/DauCuoiNgay.tsx`), /Về hôm nay/);
  assert.match(doc(`${INV}/DauCuoiNgay.tsx`), /"Lần kiểm kê gần nhất"/);
  // Hai ô ĐẦU NGÀY / CUỐI NGÀY dễ hiểu lầm là ô phải điền → đã bỏ.
  assert.doesNotMatch(kiem + doc(`${INV}/DauCuoiNgay.tsx`), /ĐẦU NGÀY|CUỐI NGÀY|>Đầu ngày<|>Cuối ngày</);
  // Hai lần trong ngày không tự thành "Đầu ngày" (lần 2 thường là kiểm lại vì lần 1 sai).
  assert.doesNotMatch(doc(`${INV}/DauCuoiNgay.tsx`), /la_dau_ngay/);
  assert.doesNotMatch(doc(`${INV}/kiem-ca-kieu.ts`), /la_dau_ngay/);
});

test("Kiểm kê lại hỏi lý do tại chỗ; máy chủ ép (kiem_ke/lan.mo_lan)", () => {
  const kiem = doc(`${INV}/KiemKeCa.tsx`);
  assert.match(kiem, /!coNhap && daKiem \? setHoiLyDo\(true\)/);
  const hoi = doc(`${INV}/HoiLyDoLan.tsx`);
  assert.match(hoi, /choDongY=\{lyDo\.trim\(\) !== ""\}/);
  assert.doesNotMatch(hoi, /window\.confirm/);
  // "★ Dùng lại số" cũng mở lần mới nên mang lý do.
  assert.match(kiem, /moLan\(phieu\.id, `Dùng lại số Lần \$\{tt\.lan_thu\}`\)/);
});

test("cột lệch ghi rõ so với đâu theo cờ máy chủ `lech_so_voi`", () => {
  const kiem = doc(`${INV}/KiemKeCa.tsx`);
  assert.match(kiem, /tt\?\.lech_so_voi/);
  assert.match(kiem, /Lệch so với \$\{soVoi\}/);
  assert.match(doc(`${INV}/ChanPhieuChot.tsx`), /báo cáo ghi lệch so với sổ/);
});
