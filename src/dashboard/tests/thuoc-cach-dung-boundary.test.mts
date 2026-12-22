import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";

const doc = (p: string) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");
const MAN = "app/(dashboard)/_lam-viec/phieu-kham/DonThuocPhieu.tsx";

test("ô chọn thuốc: quầy chỉ thuốc còn hàng; bàn khám thuốc có lô kho/quầy (Tuyền 03/12)", () => {
  const man = doc(MAN);
  assert.match(man, /chonDonViLuon \? m\.con_hang : m\.co_o_kho_quay/);
  assert.doesNotMatch(man, /Danh mục thuốc/);
  assert.match(man, /locMauThuoc\(chon, tu\)/);
});

test("bàn khám kê Liều dùng × Số ngày; số lượng do máy chủ tính, màn không nhân (03/12)", () => {
  const man = doc(MAN);
  const lib = doc("lib/phieu-kham.ts");
  assert.match(man, /oNhap\(i, d, "lieu_ngay", `Liều dùng/);
  assert.match(man, /oNhap\(i, d, "so_ngay", "Số ngày"/);
  // Đủ liều + số ngày → ô Số lượng chỉ đọc (chữ máy chủ trả), không phải ô nhập.
  assert.match(man, /const mayTinh = banKham && coKho && !!d\.lieu_ngay\?\.trim\(\) && !!d\.so_ngay\?\.trim\(\)/);
  assert.match(man, /mayTinh \? \(\s*<div key="so_luong"/);
  // Không luật nghiệp vụ trong TSX: không nhân liều × ngày ở màn.
  assert.doesNotMatch(man, /lieu_ngay[^;\n]*\*|so_ngay[^;\n]*\*/);
  // Gửi liều / số ngày lên máy chủ; đọc lại từ bản máy chủ.
  assert.match(lib, /lieu_ngay: d\.lieu_ngay\?\.trim\(\) \|\| null, so_ngay: d\.so_ngay\?\.trim\(\) \|\| null/);
  assert.match(lib, /lieu_ngay: r\.lieu_ngay \?\? ""/);
  // Đơn từ bàn khám không gửi cấu trúc → máy chủ không viết đè chữ bác sĩ.
  assert.doesNotMatch(lib, /cach_dung_ct: d\.cach_dung_ct/);
  assert.match(man, /oNhap\(i, d, "cach_dung", "Cách dùng"/);
});

test("đường cũ PR E 26/11 (máy suy số ngày / ngày hết) đã gỡ hết (Tuyền 03/12)", () => {
  for (const tep of [
    "app/(dashboard)/_lam-viec/phieu-kham/useTinhCachDung.ts",
    "app/(dashboard)/_lam-viec/phieu-kham/KyKinh.tsx",
    "components/NgayHetThuoc.tsx",
  ]) {
    assert.equal(existsSync(new URL(`../${tep}`, import.meta.url)), false, tep);
  }
  assert.doesNotMatch(doc(MAN), /Đủ dùng|useTinhCachDung|KyKinh|dongKetQua/);
  assert.doesNotMatch(doc("app/(dashboard)/thu-ngan/ChinhDonQuay.tsx"), /Dự kiến hết thuốc|useNgayHetDong/);
  assert.doesNotMatch(doc("app/print/phieu-thu/[id]/InPhieuThu.tsx"), /NgayHetThuoc|dự tính uống hết/);
  assert.doesNotMatch(doc("app/api/thuoc/[action]/route.ts"), /het-thuoc|cach-dung-tinh|cach-dung\/tinh/);
  assert.doesNotMatch(doc("lib/cach-dung.ts"), /dongKetQua|KetQuaTinh|ngay_het/);
});
