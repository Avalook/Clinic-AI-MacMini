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
    assert.match(src, /p\.dong\.length \? p\.dong : \[null\]/, `${tep}: phiếu rỗng phải còn một dòng`);
    assert.match(src, /<table data-excel-ignore/, `${tep}: bảng trên màn phải bỏ khỏi Excel`);
  }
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
