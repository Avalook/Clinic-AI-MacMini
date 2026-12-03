import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import test from "node:test";
import { runInNewContext } from "node:vm";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

// Bảng thuốc theo lô (Tuyền 03/12/2026): tên thuốc A→Z, một ô tên cao bằng cả nhóm lô
// (rowSpan, chữ giữa nhóm, to hơn một bậc), cột Lô tách sang phải, không kẻ ngang giữa
// các lô cùng thuốc. Áp ở Kiểm ca, Thuốc tại quầy, Thuốc trong kho, Chuyển kho, Kiểm kho;
// Danh mục và giá chỉ chữ to + A→Z trộn chung (thuốc đã tắt không dồn cuối).

const doc = (p: string) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");
const DIR = "app/(dashboard)/pharmacy/inventory";

const ts2js = (src: string, jsx = false) =>
  ts.transpileModule(src, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2020,
      ...(jsx ? { jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } : {}),
    },
  }).outputText;

type Nhom<T> = { r: T; nhom: string; span: number }[];
const NHOM = {} as {
  nhomThuoc: <T>(rows: T[], ten: (r: T) => string, khoa: (r: T) => string, phu?: (a: T, b: T) => number) => Nhom<T>;
  nhomLo: <T>(rows: T[]) => Nhom<T>;
  soTen: (a: string, b: string) => number;
};
runInNewContext(ts2js(doc(`${DIR}/nhom-thuoc.ts`)), { exports: NHOM });
// Mảng sinh trong VM khác "realm" — so qua JSON.
const j = (x: unknown) => JSON.parse(JSON.stringify(x));

const lo = (id: string, thuoc: string, ten: string, han: string | null) => ({
  id,
  drug_catalog_id: thuoc,
  batch_code: `L-${id}`,
  expiry_date: han,
  quantity_on_hand: 5,
  unit: "viên",
  cost_price: null,
  received_at: null,
  trang_thai_han: "con_han",
  canh_bao_han: false,
  huy_lo_txn_id: null,
  noi_chua: "QUAY",
  drug: { name_base: ten, name_raw: ten, variant: null },
});

test("A→Z theo tiếng Việt, không phân biệt hoa/thường; Đ sau D", () => {
  const ten = ["Đông trùng", "amoxicillin", "Duphaston", "Ampicillin", "Zinc"];
  assert.deepEqual([...ten].sort(NHOM.soTen), ["amoxicillin", "Ampicillin", "Duphaston", "Đông trùng", "Zinc"]);
});

test("lô cùng thuốc liền nhau, hạn gần trước; span ở dòng đầu = số lô, dòng sau = 0", () => {
  const r = NHOM.nhomLo([
    lo("z1", "t-z", "Zinc", "2027-01-01"),
    lo("d2", "t-d", "Duphaston", "2028-01-01"),
    lo("d0", "t-d", "Duphaston", null),
    lo("d1", "t-d", "Duphaston", "2027-06-01"),
  ]);
  assert.deepEqual(j(r.map((x) => [x.r.id, x.span])), [["d1", 3], ["d2", 0], ["d0", 0], ["z1", 1]]);
});

test("hai thuốc trùng tên (khác id) không xen lô nhau", () => {
  const r = NHOM.nhomLo([
    lo("a1", "t-a", "Panadol", "2027-01-01"),
    lo("b1", "t-b", "Panadol", "2026-12-01"),
    lo("a2", "t-a", "Panadol", "2027-02-01"),
  ]);
  assert.deepEqual(j(r.map((x) => [x.r.id, x.span])), [["a1", 2], ["a2", 0], ["b1", 1]]);
});

test("không đổi mảng gốc; mảng rỗng → rỗng", () => {
  const goc = [lo("z", "t-z", "Zinc", null), lo("a", "t-a", "Alpha", null)];
  NHOM.nhomLo(goc);
  assert.deepEqual(goc.map((x) => x.id), ["z", "a"]);
  assert.deepEqual(j(NHOM.nhomLo([])), []);
});

function napBang() {
  const exports: { default?: React.ComponentType<Record<string, unknown>> } = {};
  const require = createRequire(import.meta.url);
  const Nut = (p: { children?: React.ReactNode }) => React.createElement("button", { type: "button" }, p.children);
  const mock: Record<string, unknown> = {
    "next/navigation": { useRouter: () => ({ refresh() {} }) },
    "@/components/ui/Button": Nut,
    "@/components/ui/Chip": (p: { children?: React.ReactNode }) => React.createElement("span", {}, p.children),
    "../../form-ui": { INPUT: "i", TBL_HEAD: "h", TBL_WRAP: "w" },
    "./gui-kho": { guiKho: async () => ({ ok: true }), soKho: String, tienVnd: String },
    "./NhapLo": () => null,
    "./nhom-thuoc": NHOM,
  };
  runInNewContext(ts2js(doc(`${DIR}/InventoryBoard.tsx`), true), {
    exports,
    require: (p: string) => (p in mock ? mock[p] : require(p)),
  });
  assert.ok(exports.default);
  return exports.default;
}

test("bảng lô: tên thuốc vẽ MỘT ô rowSpan cho cả nhóm, thứ tự A→Z, mã lô ở cột riêng", () => {
  const Bang = napBang();
  const html = renderToStaticMarkup(
    React.createElement(Bang, {
      batches: [
        lo("z1", "t-z", "Zinc", "2027-01-01"),
        lo("d2", "t-d", "Duphaston", "2028-01-01"),
        lo("d1", "t-d", "Duphaston", "2027-06-01"),
      ],
      thuoc: [],
    }),
  );
  assert.equal(html.match(/>Duphaston</g)?.length, 1, "tên thuốc chỉ một lần");
  assert.match(html, /<td rowSpan="2" class="[^"]*align-middle[^"]*text-emph[^"]*">Duphaston/);
  assert.match(html, /<td rowSpan="1" class="[^"]*">Zinc/);
  assert.ok(html.indexOf("L-d1") < html.indexOf("L-d2") && html.indexOf("L-d2") < html.indexOf("L-z1"));
  // Kẻ ngang chỉ ở đầu mỗi thuốc: 2 thuốc → 2 hàng có đường kẻ.
  assert.equal(html.match(/<tr class="border-t border-line"/g)?.length, 2);
});

test("cả năm màn lô dùng chung nhom-thuoc (một hàm), không tự xếp / tự kẻ riêng", () => {
  for (const f of ["InventoryBoard.tsx", "ChuyenKho.tsx", "KiemKho.tsx"]) {
    const s = doc(`${DIR}/${f}`);
    assert.match(s, /nhomLo\(/, `${f} phải nhóm lô bằng nhomLo`);
    assert.match(s, /rowSpan=\{span/, `${f} phải vẽ ô tên bằng rowSpan`);
    assert.match(s, /DAU_NHOM/, `${f} phải kẻ ngang ở đầu nhóm`);
  }
  const ca = doc(`${DIR}/KiemKeCa.tsx`);
  assert.match(ca, /rowSpan=\{d\.span\}/);
  assert.match(doc(`${DIR}/dong-kiem-ca.ts`), /nhomThuoc\(/);
  // Bảng lô bỏ kẻ ngang mọi hàng (divide-y) để giữa các lô cùng thuốc không có vạch.
  for (const f of ["InventoryBoard.tsx", "KiemKho.tsx", "KiemKeCa.tsx"]) {
    assert.doesNotMatch(doc(`${DIR}/${f}`), /TBL_DIV/, f);
  }
});

test("Danh mục và giá: A→Z trộn chung (không dồn thuốc đã tắt xuống cuối), tên chữ to", () => {
  const s = doc(`${DIR}/DanhMucKho.tsx`);
  assert.match(s, /\.sort\(\(a, b\) => soTen\(a\.ten, b\.ten\)\)/);
  assert.match(s, /text-emph font-medium text-brand-700/);
});
