import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import test from "node:test";
import { runInNewContext } from "node:vm";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

// Kiểm kê đầu / cuối ca ở quầy + cột tồn của Báo cáo hàng hoá (G6, 14/10/2026):
// màn chỉ vẽ + gửi lệnh, luật ở máy chủ.

const doc = (p: string) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");

type Comp = React.ComponentType<Record<string, unknown>>;

function nap(duongDan: string, mock: Record<string, unknown>): Comp {
  const exports: { default?: Comp } = {};
  const require = createRequire(import.meta.url);
  const code = ts.transpileModule(doc(duongDan), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
  }).outputText;
  runInNewContext(code, {
    exports,
    fetch: () => new Promise(() => {}),
    require: (p: string) => (p in mock ? mock[p] : p === "./nhom-thuoc" ? NHOM : require(p)),
  });
  assert.ok(exports.default, `không nạp được ${duongDan}`);
  return exports.default;
}

type DongCanDem = { khoa: string; thuoc: string; ten: string; dv: string; maLo?: string; dauNhom?: boolean };
const NHOM: Record<string, unknown> = {};
runInNewContext(
  ts.transpileModule(doc("app/(dashboard)/pharmacy/inventory/nhom-thuoc.ts"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText,
  { exports: NHOM },
);
const DONG_KIEM: Record<string, unknown> = {};
runInNewContext(
  ts.transpileModule(doc("app/(dashboard)/pharmacy/inventory/dong-kiem-ca.ts"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText,
  { exports: DONG_KIEM, require: () => NHOM },
);

const Nut = (p: { children?: React.ReactNode }) => React.createElement("button", { type: "button" }, p.children);
const Chip = (p: { children?: React.ReactNode }) => React.createElement("span", {}, p.children);
const MOCK = {
  "@/components/ui/Button": Nut,
  "@/components/ui/Chip": Chip,
  "@/components/ui/XacNhanTaiCho": (p: { cau?: string }) => React.createElement("div", { role: "alertdialog" }, p.cau),
  "../../form-ui": { INPUT: "i", TBL_DIV: "d", TBL_HEAD: "h", TBL_WRAP: "w" },
  "./gui-kho": { soKho: (n: unknown) => String(n ?? 0) },
  "./dong-kiem-ca": DONG_KIEM,
  // 02/12: danh sách dòng lệch của hộp chốt tách khỏi KiemKeCa.tsx.
  "./DongLechChot": () => null,
  // 08/12: danh sách lần (toggle) tách khỏi KiemKeCa.tsx.
  "./DanhSachLan": { __esModule: true, default: () => null, gioVn: () => "", tenPhieu: () => "" },
  "./DauCuoiNgay": { __esModule: true, default: () => null, mauChep: () => ({ lop: "", ghi: null }) },
  // 08/12: hỏi lý do "Kiểm kê lại" và chân phiếu đã chốt tách khỏi KiemKeCa.tsx.
  "./HoiLyDoLan": () => null,
  "./ChanPhieuChot": () => null,
  // 20/11: kiểu + lời gọi API và tự lưu nháp tách khỏi KiemKeCa.tsx.
  "./kiem-ca-kieu": { goi: () => new Promise(() => {}) },
  "./gui-dem": { dongCanGui: () => [] },
  "./tu-luu-kiem-ca": {
    useTuLuuKiemCa: () => ({
      trangThai: { dang_luu: false, chua_luu: false, loi: null, luu_luc: null, tu_thu_lai: false },
      danhDau: () => {},
      luuTay: async () => true,
      doiPhieu: async (lam: () => unknown) => lam(),
    }),
    ChuTuLuu: () => null,
  },
};

test("proxy kiểm kê: danh sách trắng bước ghi, id phải là uuid, không có đường lạ", () => {
  const buoc = doc("app/api/pharmacy/kiem-ke-ca/[id]/[buoc]/route.ts");
  // Đường cũ "Sửa số đếm" đã đóng (Tuyền 08/12: sai thì kiểm lần mới, có lý do).
  assert.doesNotMatch(buoc, /"sua-so-dem"/);
  for (const b of ["dem", "chep-lan-gan-nhat", "chot", "dieu-chinh", "hoan-tac-dieu-chinh"]) {
    assert.match(buoc, new RegExp(`"${b}"`));
  }
  assert.doesNotMatch(buoc, /"dung-so-cuoi-ca-truoc"/); // cửa cũ đã xoá ở máy chủ (08/12)
  assert.match(buoc, /UUID_RE\.test\(id\)/);
  assert.match(buoc, /BUOC\.has\(buoc\)/);
  // "★ Dùng lại số" (08/12): route phải chuyển `nguon_id` (uuid) — rơi nó thì máy chủ
  // chép nhầm lần ★ gần nhất (bấm thử local 08/12 bắt được).
  assert.match(buoc, /searchParams\.get\("nguon_id"\)/);
  assert.match(buoc, /UUID_RE\.test\(nguon\)/);
  assert.match(buoc, /\$\{buoc\}` \+ qs, body\)/);
  assert.match(doc("app/api/pharmacy/kiem-ke-ca/[id]/route.ts"), /UUID_RE\.test\(id\)/);
  assert.match(doc("app/api/pharmacy/kiem-ke-ca/route.ts"), /\/api\/v1\/pharmacy\/kiem-ke-ca/);
});

test("Quầy có MỘT tab Kiểm kê (08/12), link cũ vẫn mở; bảng realtime nghe kiem_ke_ca", () => {
  const kho = doc("app/(dashboard)/pharmacy/inventory/KhoThuoc.tsx");
  assert.match(kho, /ma: "kiem_ke" as const, nhan: "Kiểm kê"/);
  assert.doesNotMatch(kho, /nhan: "Kiểm đầu ca"|nhan: "Kiểm cuối ca"|loaiCoDinh/);
  assert.match(kho, /"kiem_dau": "kiem_ke"/);
  assert.match(kho, /"kiem_cuoi": "kiem_ke"/);
  assert.match(doc("app/(dashboard)/RealtimeRefresher.tsx"), /"kiem_ke_ca",/);
});

test("KiemKeCa: nút Kiểm kê chỉ cho người ghi được; không tự tạo lần mới", () => {
  const Kiem = nap("app/(dashboard)/pharmacy/inventory/KiemKeCa.tsx", MOCK);
  const batches = [
    {
      id: "b1",
      drug_catalog_id: "t1",
      batch_code: "L1",
      unit: "viên",
      noi_chua: "QUAY",
      quantity_on_hand: 5,
      drug: { name_base: "Para", name_raw: "Para", variant: null },
    },
  ];
  const ghi = renderToStaticMarkup(React.createElement(Kiem, { batches, ghiDuoc: true }));
  assert.doesNotMatch(ghi, />Bắt đầu kiểm kê<\/button>/);
  assert.match(ghi, />Kiểm kê<\/button>/);
  const xem = renderToStaticMarkup(React.createElement(Kiem, { batches, ghiDuoc: false }));
  assert.doesNotMatch(xem, />Bắt đầu kiểm kê<\/button>/);
  assert.doesNotMatch(xem, />Kiểm kê<\/button>/);
  assert.doesNotMatch(doc("app/(dashboard)/pharmacy/inventory/KiemKeCa.tsx"), /window\.confirm/);
});

// 16/11: chuyển tồn quầy về kho trưa 16/11 để lại 145 lô QUẦY tồn 0 → Kiểm đầu ca đòi đếm
// ~100 thuốc quầy không có. Tuyền: quầy chỉ hiện thuốc đã chuyển sang.
function napDongKiem(): (b: unknown[], p: unknown[]) => DongCanDem[] {
  const ham = DONG_KIEM.dongCanDem as (b: unknown[], p: unknown[]) => DongCanDem[];
  // Mảng tạo trong vm khác realm → so bằng JSON.
  return (b, p) => JSON.parse(JSON.stringify(ham(b, p)));
}

test("Kiểm ca: chỉ đếm lô QUẦY còn thuốc — bỏ lô quầy tồn 0 và lô KHO; giữ dòng đã có trong phiếu", () => {
  const dongCanDem = napDongKiem();
  const lo = (thuoc: string, ten: string, noi: "KHO" | "QUAY", ton: number | string, dv = "hộp") => ({
    drug_catalog_id: thuoc,
    unit: dv,
    noi_chua: noi,
    quantity_on_hand: ton,
    drug: { name_base: ten, name_raw: ten, variant: null },
  });
  const ten = (r: DongCanDem[]) => r.map((d) => d.ten);
  // Quầy rỗng sau khi chuyển về kho: không có gì để đếm.
  assert.deepEqual(ten(dongCanDem([lo("a", "HetQuay", "QUAY", 0), lo("c", "ChiOKho", "KHO", 9)], [])), []);
  // Chỉ thuốc đã chuyển sang quầy (tồn > 0) mới vào; số dạng chuỗi từ API cũng đúng.
  assert.deepEqual(
    ten(dongCanDem([lo("a", "HetQuay", "QUAY", "0.000"), lo("b", "ConQuay", "QUAY", "3.000")], [])),
    ["ConQuay"],
  );
  // Cùng thuốc: đơn vị hết bỏ, đơn vị còn giữ.
  const r = dongCanDem([lo("x", "X", "QUAY", 0, "viên"), lo("x", "X", "QUAY", 2, "hộp")], []);
  assert.deepEqual(r.map((d) => d.dv), ["hộp"]);
  // Dòng đã đếm trong phiếu vẫn hiện dù lô về 0 (đã nhập số thì không được mất).
  assert.deepEqual(
    ten(dongCanDem([lo("a", "HetQuay", "QUAY", 0)], [{ drug_catalog_id: "a", don_vi: "hộp", ten: "HetQuay" }])),
    ["HetQuay"],
  );
  // KiemKeCa dùng đúng hàm này (qua `dongCuaPhieu`), không còn vòng tự tính riêng.
  const kiem = doc("app/(dashboard)/pharmacy/inventory/KiemKeCa.tsx");
  assert.match(kiem, /dongCuaPhieu\(batches, phieu\)/);
  assert.doesNotMatch(kiem, /donViCoTon/);
});

// 03/12 prod: bản sửa — màn HIỆN dòng của phiếu (theo thuốc) nhưng lúc lưu/chốt lại
// dùng dòng lô quầy → số đã nhập không khớp dòng nào → "Chưa đếm thuốc nào".
test("Kiểm ca: dòng hiện = dòng gửi — mọi số đã nhập của phiếu đều có dòng để gửi", () => {
  const dongCuaPhieu = DONG_KIEM.dongCuaPhieu as (b: unknown[], p: unknown) => DongCanDem[];
  const soDaNhap = DONG_KIEM.soDaNhap as (d: unknown[]) => Record<string, string>;
  const loQuay = [
    { id: "l1", batch_code: "L1", expiry_date: "2028-01-01", drug_catalog_id: "x", unit: "hộp", noi_chua: "QUAY", quantity_on_hand: 11, drug: { name_base: "Aktiv" } },
  ];
  const khoa = (b: unknown[], p: unknown) => new Set(JSON.parse(JSON.stringify(dongCuaPhieu(b, p))).map((d: DongCanDem) => d.khoa));
  const theoThuoc = [{ drug_catalog_id: "x", don_vi: "hộp", ten: "Aktiv", dem: 11 }];
  const theoLo = [{ ...theoThuoc[0], lo: [{ drug_batch_id: "l1", batch_code: "L1", expiry_date: "2028-01-01", dem: 11 }] }];
  for (const p of [
    { dong: theoThuoc, phieu_truoc_id: "goc", trang_thai: "NHAP" }, // bản sửa cũ, quầy đã có lô
    { dong: theoLo, phieu_truoc_id: "goc", trang_thai: "NHAP" }, // bản sửa theo lô
    { dong: theoLo, phieu_truoc_id: null, trang_thai: "NHAP" }, // phiếu thường
  ]) {
    const co = khoa(loQuay, p);
    for (const k of Object.keys(soDaNhap(p.dong))) assert.ok(co.has(k), `số của ${k} không có dòng để gửi`);
  }
  const kiem = doc("app/(dashboard)/pharmacy/inventory/KiemKeCa.tsx");
  assert.doesNotMatch(kiem, /dongCanDem\(\[\]/, "màn không được tự dựng danh sách dòng thứ hai");
});

// 02/12: đếm theo LÔ — mỗi lô quầy còn thuốc một dòng, gom dưới tên thuốc.
test("Kiểm ca theo lô: mỗi lô quầy một dòng, tên thuốc chỉ ở dòng đầu, lô gần hết hạn trước", () => {
  const dongCanDem = napDongKiem();
  const lo = (id: string, ma: string, han: string, ton: number, thuoc = "x") => ({
    id,
    batch_code: ma,
    expiry_date: han,
    drug_catalog_id: thuoc,
    unit: "gói",
    noi_chua: "QUAY",
    quantity_on_hand: ton,
    drug: { name_base: "Androgel", name_raw: "Androgel", variant: null },
  });
  const r = dongCanDem([lo("b", "B456", "2027-09-30", 10), lo("a", "A123", "2027-03-31", 14), lo("c", "C1", "2027-01-01", 0)], []);
  assert.deepEqual(r.map((d) => [d.maLo, d.dauNhom]), [["A123", true], ["B456", false]]);
  assert.deepEqual(r.map((d) => d.khoa), ["x|gói|a", "x|gói|b"]);
  // Phiếu đã đếm lô C (nay về 0) vẫn giữ dòng C; dòng theo thuốc cũ thì nhường cho dòng lô.
  const p = [{ drug_catalog_id: "x", don_vi: "gói", ten: "Androgel", lo: [{ drug_batch_id: "c", batch_code: "C1", expiry_date: "2027-01-01" }] }];
  assert.deepEqual(dongCanDem([lo("a", "A123", "2027-03-31", 14)], p).map((d) => d.maLo), ["C1", "A123"]);
  const cu = [{ drug_catalog_id: "x", don_vi: "gói", ten: "Androgel" }];
  assert.deepEqual(dongCanDem([lo("a", "A123", "2027-03-31", 14)], cu).map((d) => d.khoa), ["x|gói|a"]);
  assert.equal((DONG_KIEM.hanNgan as (s: string) => string)("2027-03-31"), "31/03/2027");
});

test("Chốt kiểm kê phải qua xác nhận TẠI CHỖ (XacNhanTaiCho), nút Chốt không gọi chốt ngay", () => {
  const nguon = doc("app/(dashboard)/pharmacy/inventory/KiemKeCa.tsx");
  assert.match(nguon, /import XacNhanTaiCho from "@\/components\/ui\/XacNhanTaiCho"/);
  assert.match(nguon, /Ghi lý do từng dòng rồi chốt: lần này thành ★ cuối ngày/);
  assert.match(nguon, /nhanDongY="★ Chốt"/);
  // Nút "Chốt kiểm kê" chỉ mở câu hỏi (kèm dòng lệch); chỉ [Chốt] trong dải mới gọi chot().
  assert.match(nguon, /onClick=\{\(\) => void batDauChot\(\)\}/);
  assert.doesNotMatch(nguon, /onClick=\{\(\) => void chot\(\)\}/);
  assert.match(nguon, /onDongY=\{\(\) => \{\s*setHoiChot\(null\);\s*void chot\(\);\s*\}\}/);
  assert.match(nguon, /onThoi=\{\(\) => \{\s*setHoiChot\(null\);/);
  assert.doesNotMatch(nguon, /window\.confirm/);
});

test("Kiểm đầu/cuối ca: tìm từng thuốc, giữ số đã nhập khi lọc, bỏ hướng dẫn thừa", () => {
  const kiem = doc("app/(dashboard)/pharmacy/inventory/KiemKeCa.tsx");
  assert.match(kiem, /aria-label="Tìm thuốc cần kiểm kê"/);
  assert.match(kiem, /const hangHien = hang\.filter/);
  assert.match(kiem, /normalize\("NFD"\)/);
  // MỘT đường ghi số đếm (20/11, soát): màn không tự POST /dem — "Lưu nháp"/"Chốt"
  // đi chung hàng đợi tự lưu (gui-dem.ts dựng dòng từ bản MỚI NHẤT lúc gửi).
  assert.doesNotMatch(kiem, /goi<[^>]*>\("POST", `\$\{URL_GOC\}\/\$\{phieu\.id\}\/dem`/);
  assert.match(kiem, /return tuLuu\.luuTay\(\);/);
  assert.match(kiem, /tuLuu\.danhDau\(\);/);
  assert.match(kiem, /<ChuTuLuu tt=\{tuLuu\.trangThai\} \/>/);
  // Đổi ngày / ca / loại / mở phiếu khác / dùng số ca trước: xả phần chưa lưu TRƯỚC,
  // qua MỘT helper `doi` (xả hỏng → ở lại phiếu cũ + báo câu, soát lần 2).
  assert.match(kiem, /const ok = await tuLuu\.doiPhieu\(lam\);\s*if \(!ok\) setLoi\(CAU_CHUA_DOI\);/);
  // 08/12 còn 4 lối (bỏ chọn ca / loại): mở lần cũ · Kiểm kê mới · Chép số · đổi ngày.
  assert.equal((kiem.match(/(?:void|await) doi\(/g) ?? []).length >= 4, true);
  assert.equal((kiem.match(/tuLuu\.doiPhieu\(/g) ?? []).length, 1, "chỉ helper `doi` gọi doiPhieu");
  // Tự thử lại thành công thì gỡ câu "chưa lưu được" (staging 20/11: câu đỏ nằm lại
  // cạnh "Đã tự lưu").
  assert.match(kiem, /setLoi\(\(l\) => \(l === CAU_CHUA_DOI \? null : l\)\);/);
  // 409 về muộn khi đã sang phiếu khác: không nạp phiếu cũ đè lên.
  assert.match(kiem, /if \(phieuHien\.current === pid\) void docLai\(pid\);/);
  // Đang hỏi "Chốt?" thì khoá ô đếm.
  assert.match(kiem, /disabled=\{!ghiDuoc \|\| hoiChot === phieu\.id\}/);
  assert.match(kiem, /Đã đếm/);
  assert.match(kiem, /hangHien\.map/);
  assert.doesNotMatch(kiem, /Đếm số thuốc thực tế trên kệ quầy/);
  assert.doesNotMatch(kiem, /Nhắc \(không chặn bán\)/);
  assert.doesNotMatch(kiem, /Bấm một lần kiểm kê để xem hoặc nhập tiếp/);
  assert.doesNotMatch(kiem, /Chưa có phiếu nào/);
  // 08/12: không còn chọn ca / loại — các lần trong ngày nằm trong toggle (DanhSachLan).
  assert.doesNotMatch(kiem, /aria-label="Ca"|aria-label="Phiếu kiểm trong ca này"|setCa\(/);
  assert.match(kiem, /<DanhSachLan ds=\{ds\} dangMo=\{phieu\?\.id \?\? null\}/);
  // Hàm `goi` (giấu câu lỗi kỹ thuật) chuyển nguyên văn sang kiem-ca-kieu.ts (20/11).
  const kieu = doc("app/(dashboard)/pharmacy/inventory/kiem-ca-kieu.ts");
  assert.match(kieu, /loi: loiKyThuat \? null : thongDiep/);
  assert.match(kieu, /loiKyThuat = \/mã lỗi/);
  assert.match(kieu, /lỗi chưa lường trước\/i/);
  assert.match(kiem, /import \{\s*goi,[\s\S]*?\} from "\.\/kiem-ca-kieu"/);
  // Mở lần: POST không gửi ngày / ca / loại — máy chủ mở lần hoặc trả nháp của cơ sở;
  // chỉ gửi lý do (bắt buộc từ lần 2 trong ngày — máy chủ ép).
  assert.match(kiem, /\("POST", URL_GOC, \{ ghi_chu: lyDo \|\| null \}\)/);
  assert.doesNotMatch(kiem, /loai: loaiDangKiem|Phiếu đầu ca trong ngày|Phiếu cuối ca trong ngày/);
});

test("Kiểm kê hai nút (08/12): ★ / đầu-cuối ngày / màu ô chép chỉ vẽ cờ máy chủ", () => {
  const kiem = doc("app/(dashboard)/pharmacy/inventory/KiemKeCa.tsx");
  const lan = doc("app/(dashboard)/pharmacy/inventory/DanhSachLan.tsx").replace(/\/\/.*|\/\*[\s\S]*?\*\//g, "");
  const dc = doc("app/(dashboard)/pharmacy/inventory/DauCuoiNgay.tsx");
  // Lần thứ mấy / ★ cuối ngày do máy chủ xếp; màn không tự đếm thứ tự.
  assert.match(lan, /g\.lan_thu/);
  assert.match(lan, /g\.nhan_lan/);
  // Tuyền 08/12: MỘT ô chọn lần, cùng hàng với ô đầu / cuối ngày; không chữ "nháp".
  assert.match(lan, /<OChon\s+aria-label="Các lần kiểm kê trong ngày"/);
  assert.doesNotMatch(lan, /<details|<nav|nháp|đang nhập/i);
  assert.doesNotMatch(lan, /Đầu ngày|Cuối ngày/); // ô chọn + lý do: kiem-ke-lan-cuoi-boundary
  assert.doesNotMatch(kiem, />\s*Lưu nháp|"Nháp"/);
  // Ô đầu / cuối ngày: ★ theo cờ `la_cuoi_ngay`, đầu ngày theo `nhac.dau_ngay`.
  assert.match(dc, /p\.la_cuoi_ngay/);
  assert.match(dc, /nhac\.dau_ngay/);
  // Màu ô: theo `chep_chua_dem` / `chep_goc` máy chủ tính, không tự so số.
  assert.match(dc, /s\.chep_chua_dem/);
  assert.match(kiem, /const mau = mauChep\(s\);/);
  // "★ Dùng lại số" chỉ theo cờ máy chủ; nút cũ Sửa số đếm · Điều chỉnh · Hoàn tác đã gỡ.
  // Ai ghi được lần ĐÃ CHỐT: cờ `sua_duoc` từng lần (người trực đúng ca / Thủ kho, #701),
  // không phải cờ chung ghiDuoc của cả tab.
  assert.match(kiem, /tt\?\.sua_duoc && tt\.dung_lai_duoc \?/);
  assert.doesNotMatch(kiem, /ghiDuoc && tt\?\./);
  assert.match(kiem, /chep-lan-gan-nhat\?nguon_id=\$\{nguon\}/);
  assert.doesNotMatch(kiem, /sua-so-dem|\/dieu-chinh`|hoan-tac-dieu-chinh/);
  assert.doesNotMatch(kiem, /phieu\.dieu_chinh_luc && !phieu\.hoan_tac_luc/);
  // Nút chép mới + câu báo số dòng đã chép / giữ gõ tay; nút cũ đã gỡ.
  assert.match(kiem, /buocPhieu<Phieu & \{ chep: KetQuaChep \}>\("chep-lan-gan-nhat"\)/);
  assert.match(kiem, /Đã chép \$\{c\.da_chep\} dòng/);
  assert.doesNotMatch(kiem, /dung-so-cuoi-ca-truoc|Dùng số cuối ca trước/);
  // Nhắc theo ngày, không chặn bán.
  assert.match(kiem, /Hôm nay chưa kiểm kê lần nào/);
});

test("Kho thuốc: lọc mã lô và các nhãn nói rõ nghĩa", () => {
  const ton = doc("app/(dashboard)/pharmacy/inventory/InventoryBoard.tsx");
  const nhap = doc("app/(dashboard)/pharmacy/inventory/PhieuNhap.tsx");
  const dm = doc("app/(dashboard)/pharmacy/inventory/DanhMucKho.tsx");
  const baoCao = doc("app/(dashboard)/pharmacy/inventory/XuatNhapTon.tsx");
  assert.match(ton, /aria-label="Lọc tồn kho theo tên thuốc hoặc mã lô"/);
  assert.match(ton, /placeholder="Nhập tên thuốc hoặc mã lô/);
  assert.match(nhap, /Thêm thuốc vào phiếu nhập/);
  assert.match(dm, /Thông tin thuốc cần kiểm tra/);
  assert.doesNotMatch(baoCao, /Các cột nghĩa là gì/);
});

const dong = (kho: unknown) => ({
  ma: "SP1",
  ten: "Para",
  don_vi: "viên",
  khoa: "t1",
  sl_ban: 10,
  doanh_thu: 100000,
  sl_tra: 0,
  gia_tri_tra: 0,
  doanh_thu_thuan: 100000,
  kho,
});

test("Báo cáo hàng hoá: cột tồn ĐÚNG THỨ TỰ khách chốt; không có khối kho thì khuôn cũ", () => {
  const Bang = nap("app/(dashboard)/reports/BangHangHoa.tsx", {});
  const tong = { so_mat_hang: 1, sl_ban: 10, doanh_thu: 100000, sl_tra: 0, gia_tri_tra: 0, doanh_thu_thuan: 100000 };
  const moi = renderToStaticMarkup(
    React.createElement(Bang, {
      hh: {
        co_ton: true,
        tong,
        dong: [
          dong({
            giao_chua_gan_lo: null,
            theo_don_vi: [
              { don_vi: "viên", ton_dau: 20, nhap: 5, sl_ban: 4, sl_tra: 1, khac: 0, ton_cuoi: 22, kiem_ke: 21, lech: -1, da_thu_chua_giao: 6 },
            ],
          }),
        ],
      },
    }),
  );
  const cot = [...moi.matchAll(/<th[^>]*>([^<]*)<\/th>/g)].map((m) => m[1]);
  assert.deepEqual(cot, [
    "Mã hàng", "Tên hàng", "Tồn đầu", "Nhập trong ca", "SL bán", "SL trả", "Tồn cuối ca",
    "Kiểm kê", "Lệch", "Đã thu chưa giao", "Doanh thu", "GT trả", "Doanh thu thuần",
  ]);
  assert.match(moi, /-1/); // lệch hiện
  assert.match(moi, /21/); // kiểm kê hiện
  const cu = renderToStaticMarkup(React.createElement(Bang, { hh: { tong, dong: [dong(undefined)] } }));
  assert.doesNotMatch(cu, /Tồn đầu/);
  assert.match(cu, /SL Bán/);
});

test("Báo cáo hàng hoá: chưa kiểm cuối ca thì Kiểm kê / Lệch là '—', không suy ra", () => {
  const Bang = nap("app/(dashboard)/reports/BangHangHoa.tsx", {});
  const html = renderToStaticMarkup(
    React.createElement(Bang, {
      hh: {
        co_ton: true,
        tong: { so_mat_hang: 1, sl_ban: 0, doanh_thu: 0, sl_tra: 0, gia_tri_tra: 0, doanh_thu_thuan: 0 },
        dong: [
          dong({
            giao_chua_gan_lo: 3,
            theo_don_vi: [
              { don_vi: "viên", ton_dau: 1, nhap: 0, sl_ban: 0, sl_tra: 0, khac: 2, ton_cuoi: 3, kiem_ke: null, lech: null, da_thu_chua_giao: 0 },
            ],
          }),
        ],
      },
    }),
  );
  assert.match(html, /Đã giao chưa gắn lô: 3/);
  assert.match(html, /gồm ±điều chỉnh\/huỷ/);
  assert.equal([...html.matchAll(/<span class="block whitespace-nowrap">—<\/span>/g)].length >= 2, true);
});

test("Chốt: dòng lệch bắt lý do từng dòng, giờ gõ gửi kèm số đếm", () => {
  const nguon = doc("app/(dashboard)/pharmacy/inventory/KiemKeCa.tsx");
  assert.match(nguon, /xem-lech/);
  assert.match(nguon, /ly_do_dong/);
  assert.match(nguon, /choDongY=\{\(lechCho \?\? \[\]\)\.every/);
  // Giờ gõ từng ô gửi kèm số (20/11: dựng ở gui-dem.ts, màn ghi giờ lúc gõ).
  assert.match(nguon, /setGioGo\(\(g\) => \(\{ \.\.\.g, \[d\.khoa\]: new Date\(\)\.toISOString\(\) \}\)\)/);
  assert.match(doc("app/(dashboard)/pharmacy/inventory/gui-dem.ts"), /dem_luc: m\.gioGo\[d\.khoa\]/);
  assert.match(nguon, /Còn dòng chưa khớp/);
});
