import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

// 03/12/2026 (Tuyền duyệt): bỏ ĐƯỜNG CŨ "khách trả thuốc" — ô "Khách trả" ở Nhà thuốc và
// màn "Thuốc trả chờ kiểm". Đường mới là popup ở Kho → Nhập thuốc. Bài này canh để
// đường cũ không mọc lại (chuỗi ghép từng mảnh để chính bài này không tự khớp).

const APP = fileURLToPath(new URL("../app/", import.meta.url));

function* tep(dir: string): Generator<string> {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) yield* tep(p);
    else if (/\.(tsx?|mts)$/.test(e.name)) yield p;
  }
}

test("màn ThuocTraChoKiem đã xoá", () => {
  const tenTep = ["Thuoc", "Tra", "Cho", "Kiem"].join("");
  assert.equal(existsSync(path.join(APP, `(dashboard)/pharmacy/inventory/${tenTep}.tsx`)), false);
});

test("không còn chuỗi đường cũ trong src/dashboard/app", () => {
  const cam = [
    ["pharmacy/khach", "-tra\""].join(""),
    ["'khach", "-tra'"].join(""),
    ["\"khach", "-tra\""].join(""),
    ["thuoc-tra", "-cho-kiem"].join(""),
    ["xu-ly", "-thuoc-tra"].join(""),
    ["Thuoc", "Tra", "Cho", "Kiem"].join(""),
    ["cho", "_kiem"].join(""),
    ["Chờ", " kiểm"].join(""),
    ["chờ", " kiểm"].join(""),
  ];
  const vi_pham: string[] = [];
  for (const f of tep(APP)) {
    const s = readFileSync(f, "utf8");
    for (const c of cam) if (s.includes(c)) vi_pham.push(`${path.relative(APP, f)}: ${c}`);
  }
  assert.deepEqual(vi_pham, []);
});
