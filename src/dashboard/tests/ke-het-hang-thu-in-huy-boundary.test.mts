// Kê thuốc hết hàng ở bàn khám + In / Huỷ đơn chờ thu (Tuyền 03/12/2026,
// `docs/KE-HOACH-DON-THUOC-LIEU-NGAY.md` việc 1 + 3). Đọc mã nguồn: màn chỉ chép cờ
// máy chủ, không suy luật; huỷ dùng lại đúng đường "Khách không mua đơn này".
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const GOC = new URL("../", import.meta.url);
const boChuThich = (ma: string) =>
  ma.replace(/\/\/.*$/gm, "").replace(/\/\*[\s\S]*?\*\//g, "");
const doc = (p: string) => boChuThich(readFileSync(new URL(p, GOC), "utf8"));

const donThuoc = doc("app/(dashboard)/_lam-viec/phieu-kham/DonThuocPhieu.tsx");
const chip = doc("app/(dashboard)/_lam-viec/phieu-kham/ChipHetKhoQuay.tsx");
const chinh = doc("app/(dashboard)/thu-ngan/ChinhDonQuay.tsx");
const quay = doc("app/(dashboard)/thu-ngan/QuayThuNgan.tsx");
const nut = doc("app/(dashboard)/thu-ngan/NutInHuyDonChoThu.tsx");
const inDon = doc("app/print/don-thuoc-chua-thu/[visitId]/InDonChuaThu.tsx");
const proxy = doc("app/api/cashier/route.ts");
const banLe = doc("app/(dashboard)/pharmacy/BanLeThu.tsx");
const board = doc("app/(dashboard)/pharmacy/PharmacyBoard.tsx");

test("bàn khám: chip 'Hết ở cả kho và quầy' theo CỜ máy chủ, không suy từ chữ tồn", () => {
  assert.match(donThuoc, /<ChipHetKhoQuay het=\{m\.het_ca_kho_quay\} \/>/);
  assert.match(chip, /Hết ở cả kho và quầy/);
  assert.doesNotMatch(chip + donThuoc, /ton_chu\s*===\s*"hết hàng"/);
});

test("thu ngân: dòng hết hàng hiện TRỐNG (tính ra), tích → báo, không gọi chọn", () => {
  assert.match(chinh, /checked=\{d\.mua && !khoa\[d\.id\]\?\.hetHang\}/);
  assert.match(
    chinh,
    /e\.target\.checked && khoa\[d\.id\]\?\.hetHang \? setLoiTaiCho\(CAU_HET_HANG\) : void chon\(d, e\.target\.checked\)/,
  );
});

test("In + Huỷ đơn chỉ ở khối thuốc đơn bác sĩ kê, chưa thu, không chờ xác minh", () => {
  assert.match(quay, /\{huyIn && visitId && !daThu && !cho \? <NutInHuyDonChoThu visitId=\{visitId\} onDoi=\{onDoi\} \/> : null\}/);
  assert.equal((quay.match(/\bhuyIn\b\n/g) ?? []).length, 1, "chỉ MỘT nơi bật huyIn (thuốc của lượt khám)");
  assert.match(quay, /<DonVuaHuy onDoi=/, "dải mở lại sống ngoài lượt (lượt rời hàng chờ sau huỷ)");
});

test("Huỷ / Mở lại dùng lại đúng đường của nhà thuốc — không đường thứ hai", () => {
  assert.match(nut, /goi\("khong-lay-ca-don", \{ visit_id: visitId, ly_do: lyDo\.trim\(\) \}\)/);
  assert.match(nut, /goi\("mo-lai-ca-don", \{ visit_id: visitId \}\)/);
  assert.match(nut, /"Idempotency-Key": khoaThaoTac\(thaoTac\)/);
  assert.match(nut, /choDongY=\{!!lyDo\.trim\(\)\}/, "lý do bắt buộc");
});

test("bản in đơn chưa thu: ghi CHƯA THU TIỀN, đọc đúng một đường máy chủ", () => {
  assert.match(inDon, /Chưa thu tiền/);
  assert.match(inDon, /\/api\/cashier\?xem=don-chua-thu&id=/);
  assert.match(proxy, /`\/api\/v1\/cashier\/don-chua-thu\/\$\{id\}`/);
  assert.match(nut, /\/print\/don-thuoc-chua-thu\/\$\{visitId\}/);
});

test("/pharmacy: lượt KHÁM có đơn hiện khối thu cho người có quyền thu thuốc", () => {
  assert.match(board, /l\.ban_le \? \(m\.duoc_mo_ban_le \? "ban-le" : null\) : m\.duoc_thu_thuoc && l\.dong\.length > 0 \? "kham"/);
  assert.match(board, /phieuThu\(luot, man\) === "kham" \? \(\s*<BanLeThu[^>]*kham \/>/);
  assert.match(banLe, /kham\b/);
});
