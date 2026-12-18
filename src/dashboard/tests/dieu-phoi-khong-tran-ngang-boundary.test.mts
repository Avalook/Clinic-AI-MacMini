// Điều phối ca trên điện thoại 375 bị kéo rộng 792px (bấm staging 18/12/2026):
// lưới chỉ khai cột ở `sm:`/`lg:` thì dưới cỡ đó cột ngầm định giãn theo nội
// dung dài nhất (dòng `truncate` ở Lịch sử điều phối, bảng `min-w-120` ở Khách
// chờ quá lâu). `grid-cols-1` = repeat(1, minmax(0, 1fr)) cho cột co theo khung.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const queues = readFileSync(
  new URL("../app/(dashboard)/truong-ca/QueuesClient.tsx", import.meta.url),
  "utf8",
);

const luoiTheoCo = [...queues.matchAll(/className="(grid [^"]*)"/g)]
  .map((m) => m[1])
  .filter((c) => /\b(sm|md|lg|xl|2xl):grid-cols-/.test(c));

test("Điều phối ca: có lưới chia cột theo cỡ màn để canh", () => {
  assert.ok(luoiTheoCo.length >= 2, `chỉ thấy ${luoiTheoCo.length} lưới`);
});

test("Điều phối ca: mọi lưới chia cột theo cỡ màn khai grid-cols-1 ở cỡ nhỏ", () => {
  for (const c of luoiTheoCo) {
    assert.match(c, /(^|\s)grid-cols-1(\s|$)/, `lưới thiếu grid-cols-1: "${c}"`);
  }
});
