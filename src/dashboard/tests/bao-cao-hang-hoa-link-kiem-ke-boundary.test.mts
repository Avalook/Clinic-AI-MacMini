import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

// Báo cáo hàng hoá → link "Xem các lần kiểm kê" (Notion 16/10/2026; 08/12 gộp đầu /
// cuối ca): link phải tồn tại, mở ĐÚNG tab Kiểm kê (kèm ngày đang xem), và chỉ hiện
// khi người xem mở được `/pharmacy/inventory` (cùng cửa trang đích — không link chết).

const doc = (p: string) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");

const BAO_CAO = "app/(dashboard)/reports/BaoCaoHangHoa.tsx";
const TRANG_BAO_CAO = "app/(dashboard)/reports/page.tsx";
const TRANG_KHO = "app/(dashboard)/pharmacy/inventory/page.tsx";
const KHO = "app/(dashboard)/pharmacy/inventory/KhoThuoc.tsx";
const KIEM_KE = "app/(dashboard)/pharmacy/inventory/KiemKeCa.tsx";

test("BangHangHoa/BaoCaoHangHoa: có link tới tab Kiểm kê của kho thuốc", () => {
  const s = doc(BAO_CAO);
  assert.match(s, /Xem các lần kiểm kê/);
  assert.match(s, /href=\{`\/pharmacy\/inventory\?\$\{linkKiemKe\}`\}/);
  assert.match(s, /tab: "kiem-ke-ca"/);
  // mang theo ngày đang xem, chỉ khi xem MỘT ngày; không còn ca (08/12)
  assert.match(s, /\.\.\.\(motNgay \? \{ ngay: khoang\.tu \} : \{\}\)/);
  const dau = s.indexOf("const linkKiemKe");
  assert.doesNotMatch(s.slice(dau, s.indexOf(".toString()", dau)), /\{ ca \}/);
  // dùng thành phần có sẵn, không màu / cỡ tự chế
  assert.match(s, /buttonClass\("secondary", "sm"\)/);
});

test("link chỉ hiện khi có quyền mở màn kho và chỉ ở bảng Thuốc", () => {
  const s = doc(BAO_CAO);
  assert.match(s, /moKiemKe && loai === "thuoc"/);
  assert.match(s, /moKiemKe = false/);
  const t = doc(TRANG_BAO_CAO);
  assert.match(t, /await moDuocMan\("\/pharmacy\/inventory"\)/);
  assert.match(t, /moKiemKe=\{moKiemKe\}/);
});

test("/pharmacy/inventory đọc ?tab= ?ngay= và truyền xuống, tham số lạ bị bỏ", () => {
  const p = doc(TRANG_KHO);
  assert.match(p, /searchParams/);
  assert.match(p, /NGAY_HOP_LE\.test\(ngay\)/);
  assert.doesNotMatch(p, /CA_HOP_LE|caKiemKe/); // link cũ còn &ca= thì bỏ qua (08/12)
  assert.match(p, /tabDau=\{tab\}/);
  const k = doc(KHO);
  assert.match(k, /useState<Tab>\(\(\) => tabTuUrl\(tabDau\)\)/);
  assert.match(k, /replace\(\/-\/g, "_"\)/); // kiem-ke-ca → kiem_ke_ca
  assert.match(k, /"kiem_ke_ca": "kiem_ke"/); // link cũ → tab Kiểm kê (08/12)
  assert.match(k, /<KiemKeCa batches=\{batches\} ghiDuoc=\{ghiDuoc\} ngayDau=\{ngayKiemKe\} \/>/);
});

test("KiemKeCa: mở đúng ngày từ link; nhắc máy chủ không đè ngày đang xem", () => {
  const s = doc(KIEM_KE);
  assert.match(s, /useState\(\(\) => ngayDau \?\? homNayVn\(\)\)/);
  assert.match(s, /if \(n\.ok\) setNhac\(n\.data\)/);
  assert.doesNotMatch(s, /caDau|giuCaDau/);
});
