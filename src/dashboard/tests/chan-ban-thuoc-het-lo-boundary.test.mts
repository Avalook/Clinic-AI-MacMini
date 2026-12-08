// Chỉ bán thuốc có lô thật ở quầy / kho (Tuyền chốt 30/11/2026, kế hoạch
// `docs/KE-HOACH-CHAN-BAN-THUOC-HET-LO.md`, PR 2 — màn hình).
//
// 1. Bàn khám không còn nút "+ Thuốc ngoài danh mục"; máy chủ từ chối tên lạ (422).
//    Từ 03/12 bàn khám KÊ ĐƯỢC thuốc hết hàng (chip cảnh báo) nhưng chỉ thuốc có lô ở
//    kho / quầy (`co_o_kho_quay`, lô về 0 vẫn hiện) — quầy vẫn lọc `con_hang`.
// 2. Quầy thu thuốc (mọi lối: `/thu-ngan/thuoc`, `/thu-ngan/dich-vu` ca_hai, bán lẻ
//    `/pharmacy`) hiện dòng `khoa` của hoá đơn máy chủ: xám, lý do `ly_do_khoa` dưới
//    tên, không tiền dòng. Màn không tự viết lý do, không tự cộng tiền.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const GOC = new URL("../", import.meta.url);
const boChuThich = (ma: string) =>
  ma.replace(/\/\/.*$/gm, "").replace(/\/\*[\s\S]*?\*\//g, "");
const doc = (p: string) => boChuThich(readFileSync(new URL(p, GOC), "utf8"));

const donThuoc = doc("app/(dashboard)/_lam-viec/phieu-kham/DonThuocPhieu.tsx");
const khoa = doc("app/(dashboard)/thu-ngan/DongThuocKhoa.tsx");
const quay = doc("app/(dashboard)/thu-ngan/QuayThuNgan.tsx");
const chinh = doc("app/(dashboard)/thu-ngan/ChinhDonQuay.tsx");
const banLe = doc("app/(dashboard)/pharmacy/BanLeThu.tsx");
const thuan = doc("lib/dong-thuoc-khoa.ts");

test("bàn khám: không còn dòng ngoài danh mục; quầy lọc còn hàng, bàn khám lọc có lô", () => {
  assert.doesNotMatch(donThuoc, /Thuốc ngoài danh mục/);
  assert.doesNotMatch(donThuoc, /ngoaiDanhMuc|dongNgoaiDanhMuc|OTenTuDo/);
  assert.match(donThuoc, /chonDonViLuon \? m\.con_hang : m\.co_o_kho_quay/);
  // Cả kho hàm dựng dòng trống cũng đã gỡ — không màn nào thêm lại được.
  assert.doesNotMatch(doc("lib/phieu-kham.ts"), /dongNgoaiDanhMuc/);
  assert.doesNotMatch(chinh, /ngoaiDanhMuc/);
});

test("khối thu: dòng khoá hiện ly_do_khoa, không có tiền dòng", () => {
  assert.match(quay, /<DongHoaDonThu key=\{d\.source_id\} d=\{d\} tien=\{tien\} \/>/);
  const nhanh = khoa.slice(khoa.indexOf("if (d.khoa) {"), khoa.indexOf("return (", khoa.indexOf("if (d.khoa) {") + 30));
  assert.match(nhanh, /\{d\.ly_do_khoa\}/, "dòng khoá phải hiện lý do của máy chủ");
  assert.doesNotMatch(nhanh, /thanh_tien|don_gia/, "dòng khoá không có tiền dòng");
  assert.match(nhanh, /bg-surface-muted/, "dòng khoá xám");
});

test("mọi dòng khoá: nút thu vô hiệu (máy chủ thu_duoc) kèm câu rõ", () => {
  assert.match(quay, /<CauMoiDongKhoa dong=\{hd\.dong\} \/>/);
  assert.match(khoa, /không có khoản nào để thu/);
  assert.match(quay, /!hd\.thu_duoc \|\|/, "nút Tạo bill vẫn theo cờ thu_duoc của máy chủ");
  // Bấm thật 30/11: dòng vừa khoá → khối Giảm giá gỡ ra nhưng số cũ của nó giữ "Tổng
  // 220.000đ" trong khi tong = 0. Giảm giá chỉ tính khi khối ấy đang gắn.
  assert.match(quay, /const giamGia = moGiam \? giamMoi : null;/);
});

test("ô 'Khách lấy thuốc nào?' ở MỌI lối nhận lý do khoá từ hoá đơn máy chủ", () => {
  assert.match(quay, /khoa=\{lyDoKhoaTheoDong\(l\.hoa_don\?\.thuoc\?\.dong\)\}/);
  assert.match(banLe, /khoa=\{lyDoKhoaTheoDong\(doc\.hoa_don\?\.dong\)\}/);
  assert.match(chinh, /<LyDoKhoaDong lyDo=\{khoa\[d\.id\]\?\.lyDo\} \/>/);
  // Ô số chỉ đọc cờ máy chủ `sua_so_mo_khoa` (qua `khoaOSo`), không suy từ danh mục.
  assert.match(chinh, /const hetHan = khoaOSo\(khoa\[d\.id\]\);/);
  assert.match(chinh, /disabled=\{!d\.mua \|\| d\.da_chot \|\| hetHan\}/);
  assert.doesNotMatch(khoa + chinh + thuan, /con_hang/);
  // Màn không tự viết lại / so chữ lý do của máy chủ.
  assert.doesNotMatch(khoa + chinh + thuan, /Hết ở quầy và kho|Chỉ còn/);
});

test("dòng khoá ở 'Khách lấy thuốc nào?': không đơn giá, không ngày hết thuốc", () => {
  assert.match(chinh, /drug_catalog_id: d\.mua && !khoa\[d\.id\] \? d\.drug_catalog_id : null/);
  assert.match(chinh, /\{het\[d\.id\] && !khoa\[d\.id\] \? <Chip/);
  assert.match(chinh, /\{khoa\[d\.id\] \? null : <span[^>]*>\{d\.gia !== null \? tienVn\(d\.gia\)/);
  assert.match(chinh, /\(d\.don_vi_chon \?\? \[\]\)\.length > 1 && !khoa\[d\.id\] \?/, "bảng giá từng đơn vị cũng ẩn");
});

test("quầy 'Lấy thêm' luôn CHỌN đơn vị của kho, không gõ ĐVT tự do", () => {
  assert.match(chinh, /<DonThuocPhieu[\s\S]*?chonDonViLuon[\s\S]*?\/>/);
  assert.match(donThuoc, /const chonDv = !chiDoc && coKho && \(cacDv\.length > 1 \|\| chonDonViLuon\);/);
});
