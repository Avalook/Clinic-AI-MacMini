import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

// Tuyền 07/12/2026: Excel kho thuốc phải giống bảng trên màn (tên + lô + hạn từng dòng),
// phiếu nhập / chuyển / kiểm / khách trả phải có cột Thuốc cho từng mã phiếu; và dòng
// Tổng của khối thu (Cấp thuốc + Thu ngân thuốc) nằm giữa Giảm giá và Xuất hoá đơn.

const doc = (p: string) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");
const KHO = "app/(dashboard)/pharmacy/inventory/";

test("phiếu đã lưu: bảng ẩn một dòng mỗi thuốc + bảng trên màn không xuất trùng", () => {
  for (const [tep, cotThuoc] of [
    ["DanhSachPhieu.tsx", '"Thuốc"'],
    ["PhieuNhapDaLuu.tsx", '"Thuốc"'],
    ["ChuyenKho.tsx", '"Thuốc"'],
  ] as const) {
    const src = doc(KHO + tep);
    assert.match(src, /<BangChiXuat/, `${tep}: thiếu bảng xuất`);
    assert.ok(src.includes(cotThuoc), `${tep}: bảng xuất thiếu cột Thuốc`);
    assert.match(src, /chung: \[p\.ma_phieu/, `${tep}: mã phiếu phải là ô chung (gộp dọc), không lặp mỗi dòng`);
    assert.match(src, /con: p\.dong\.map/, `${tep}: mỗi thuốc một hàng`);
    assert.match(src, /<table data-excel-ignore/, `${tep}: bảng trên màn phải bỏ khỏi Excel`);
  }
  const bang = doc("components/ui/BangChiXuat.tsx");
  assert.match(bang, /n\.con\.length \? n\.con : \[\[\]\]/, "phiếu rỗng vẫn một hàng");
  assert.match(bang, /rowSpan=\{rowSpan\}/, "ô chung gộp dọc qua các dòng thuốc");
});

test("xuất ra .xlsx (gộp ô được), không còn CSV", () => {
  const x = doc("lib/xuat-bang-excel.ts");
  assert.match(x, /\.xlsx`/);
  assert.doesNotMatch(x, /text\/csv|\.csv`/);
});

test("Thu tiền dịch vụ: Tổng nằm sau Giảm giá, trước Xuất hoá đơn; hàng nút không còn số tổng", () => {
  const h = doc("app/(dashboard)/thu-ngan/HoaDonMot.tsx");
  const giam = h.indexOf("<GiamGia ");
  const tong = h.indexOf("Tổng:");
  const congTy = h.indexOf("<CongTyKhiThu");
  assert.ok(giam > 0 && tong > giam && congTy > tong, "thứ tự Giảm giá → Tổng → Xuất hoá đơn");
  assert.doesNotMatch(h, /text-emph font-semibold tabular-nums/, "số tổng cạnh nút Tạo bill đã chuyển lên");
});

test("bảng lô: tên thuốc (nút xem thẻ) giữ trong Excel, cột thao tác bỏ, số tồn thô", () => {
  const b = doc(KHO + "InventoryBoard.tsx");
  assert.match(b, /data-excel-keep/);
  assert.match(b, /<th data-excel-ignore/);
  assert.match(b, /<td data-excel-ignore className="whitespace-nowrap/);
  assert.match(b, /data-excel-value=\{b\.quantity_on_hand\}/);
  assert.match(b, /key=\{`\$\{b\.id\}-thao-tac`\} data-excel-ignore/);
  const dm = doc(KHO + "DanhMucKho.tsx");
  assert.match(dm, /data-excel-keep/);
});

test("khối thu: Tổng nằm sau Giảm giá, trước Xuất hoá đơn về công ty", () => {
  const q = doc("app/(dashboard)/thu-ngan/QuayThuNgan.tsx");
  const than = q.slice(q.indexOf("export function NhomThu"));
  const giam = than.indexOf("<GiamGia ");
  const tong = than.indexOf("Tổng:");
  const congTy = than.indexOf("<CongTyKhiThu");
  const nutTao = than.indexOf('"Tạo bill"');
  assert.ok(giam > 0 && tong > giam, "Tổng phải sau Giảm giá");
  assert.ok(congTy > tong, "Tổng phải trước Xuất hoá đơn về công ty");
  assert.equal(than.indexOf("Tổng:", tong + 1) > -1 && than.indexOf("Tổng:", tong + 1) < nutTao, false,
    "không còn dòng Tổng thứ hai cạnh nút Tạo bill");
});

test("Báo cáo tổng hợp: Excel giống bảng — tên thuốc giữ, số thô, trang tính mang tên bảng (08/12)", () => {
  const b = doc(KHO + "BaoCaoTongHop.tsx");
  assert.match(b, /data-excel-keep/, "nút tên thuốc phải giữ chữ trong Excel");
  assert.match(b, /data-excel-value=\{d\[c\.ma\]\}/, "cột số ghi số thô, không chữ '1.050'");
  assert.match(b, /data-excel-ten=\{bang \?/);
  assert.match(b, /rowSpan=\{2\}[\s\S]*colSpan=\{Math\.max\(cot\.length, 1\)\}/, "hai tầng tiêu đề — bộ xuất đọc đủ (trangTuLuoi)");
  assert.match(doc("lib/xuat-bang-excel.ts"), /querySelectorAll\("thead tr"\), docHang\)/, "đọc MỌI hàng thead, không chỉ hàng cuối");
});
