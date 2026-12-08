import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

// Khách trả thuốc (docs/KE-HOACH-KHACH-TRA-THUOC.md; 08/12 Tuyền chuyển sang QUẦY → tab
// Khách trả thuốc). Canh các chỗ nối: tab ở QUẦY, Nhập thuốc hết đường cũ, proxy chỉ
// chuyển tiếp, nút in tách khỏi Ghi nhận, nút "Phiếu hoàn thuốc" chỉ hiện theo cờ máy chủ.

const doc = (p: string) => readFileSync(new URL(`../app/${p}`, import.meta.url), "utf8");
const KHO = "(dashboard)/pharmacy/inventory";

test("08/12: Khách trả thuốc là tab ở QUẦY; Kho → Nhập thuốc hết đường cũ", () => {
  const kho = doc(`${KHO}/KhoThuoc.tsx`);
  assert.match(kho, /TAB_QUAY[^\n]*"khach_tra"/);
  assert.match(kho, /ma: "khach_tra" as const, nhan: "Khách trả thuốc"/);
  assert.match(kho, /tab === "khach_tra" \? \(\s*<PhieuKhachTra ghiDuoc=\{ghiQuay\} \/>/); // luật QUẦY (08/12)
  // Đường cũ chết: Phiếu nhập không còn nút gạt / hộp khách trả, chỉ phiếu NCC.
  const pn = doc(`${KHO}/PhieuNhap.tsx`);
  assert.doesNotMatch(pn, /NguonNhap|KhachTraThuoc|PhieuNhapDaLuu|PhieuKhachTra/);
  assert.ok(pn.includes('<DanhSachPhieu loai="NHAP"'));
  assert.doesNotMatch(doc(`${KHO}/DanhSachPhieu.tsx`), /Khách trả thuốc/);
  // Tab mới: nút mở hộp (chỉ khi được ghi) + danh sách HT- có In / Hoàn tác.
  const tab = doc(`${KHO}/PhieuKhachTra.tsx`);
  assert.match(tab, /\{ghiDuoc \? \([\s\S]*?Khách trả thuốc[\s\S]*?\) : null\}/);
  assert.ok(tab.includes("<HopKhachTra onDong={dongHop} onDaGhi={daGhi} />"));
  for (const chu of ['"khach-tra-phieu"', '"khach-tra-hoan-tac"', "inPhieuHoan(p.id)"]) {
    assert.ok(tab.includes(chu), `PhieuKhachTra thiếu ${chu}`);
  }
});

test("Hộp Khách trả thuốc: tìm khách, phiếu thu, nơi về, Ghi nhận / Huỷ", () => {
  const kt = doc(`${KHO}/KhachTraThuoc.tsx`);
  for (const chu of [
    "export function HopKhachTra",
    "Khách trả thuốc",
    "Tìm khách: SĐT, tên, mã khách",
    "Chỉnh sửa phiếu hoàn thuốc",
    "Chọn phiếu thu khách mang trả",
    "<DanhSachPhieuThu",
    "Nhập thuốc về",
    "Ghi nhận",
    "Huỷ",
  ]) {
    assert.ok(kt.includes(chu), `thiếu "${chu}"`);
  }
  // Tuyền 03/12: khách → phiếu thu → bấm phiếu nào mới bung phiếu ấy. Cờ "đã trả
  // hết" do máy chủ tính (`da_tra_het`, `con_tra_duoc`) — màn không tự so số.
  const pt = doc(`${KHO}/PhieuThuTra.tsx`);
  for (const chu of ["aria-expanded={dangMo}", "Tiền trả lại", "p.con_tra_duoc", "d.da_tra_het"]) {
    assert.ok(pt.includes(chu), `PhieuThuTra thiếu "${chu}"`);
  }
  assert.doesNotMatch(pt + kt, /Number\(d\.con_tra\)\s*<=/);
  // In là nút riêng (icon máy in), chỉ bấm được sau khi đã ghi.
  assert.match(kt, /aria-label="In phiếu hoàn thuốc"[\s\S]*disabled=\{!daGhi\}/);
});

test("màn không tự tính tiền trả lại — lấy từ xem-truoc của máy chủ", () => {
  const kt = doc(`${KHO}/KhachTraThuoc.tsx`);
  assert.ok(kt.includes('"khach-tra-xem-truoc"'));
  assert.doesNotMatch(kt, /\*\s*Number\(d\.tien\)|don_gia/);
});

test("proxy chỉ chuyển tiếp tới /pharmacy/khach-tra-thuoc/* và chặn id không phải uuid", () => {
  const r = doc("api/pharmacy/[action]/route.ts");
  for (const duong of ["xem-truoc", "ghi", "hoan-tac", "tim-khach", "don", "phieu", "phieu-in"]) {
    assert.ok(r.includes(`/api/v1/pharmacy/khach-tra-thuoc/${duong}`), duong);
  }
  assert.match(r, /"khach-tra-phieu-in"[\s\S]*?UUID_RE\.test\(phieu\)[\s\S]*?UUID_RE\.test\(luot\)/);
});

test("Khách hàng: nút Phiếu hoàn thuốc chỉ hiện khi máy chủ báo co_phieu_hoan", () => {
  const t = doc("(dashboard)/customers/ThanhLuotKham.tsx");
  assert.match(t, /luotChon\.co_phieu_hoan \?[\s\S]*?Phiếu hoàn thuốc/);
  assert.ok(doc("(dashboard)/customers/page.tsx").includes("co_phieu_hoan: a.co_phieu_hoan ?? false"));
  const inPh = doc("print/phieu-hoan-thuoc/InPhieuHoanThuoc.tsx");
  assert.ok(inPh.includes('"khach-tra-phieu-in"'));
  // Tuyền 03/12: hai bên ký = Khách hàng + Người ghi nhận, điền sẵn tên.
  for (const chu of ["Khách hàng", "Người ghi nhận", "{p.khach ?? \"\"}", "{p.nguoi_tao ?? \"\"}"]) {
    assert.ok(inPh.includes(chu), `phiếu in thiếu "${chu}"`);
  }
  assert.doesNotMatch(inPh, /Khách trả\s*</);
  // Tuyền 03/12: Danh sách bệnh nhân → mỗi phiếu hoàn một dòng, bấm ra phiếu in.
  assert.ok(doc("(dashboard)/patient-list/PatientListView.tsx").includes("<PhieuHoanCuaKhach"));
  const pk = doc("(dashboard)/patient-list/PhieuHoanCuaKhach.tsx");
  assert.ok(pk.includes('"khach-tra-phieu-cua-khach"') && pk.includes("inPhieuHoan(p.id)"));
});
