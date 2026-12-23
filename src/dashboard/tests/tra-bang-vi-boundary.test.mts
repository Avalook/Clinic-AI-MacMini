import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { xemTraVi } from "../lib/hinh-thuc-thu.ts";

// Bấm thật trên staging 23/12: thu ngân chọn Ví, ví vừa hết (máy khác tiêu, hoặc bấm
// lần hai) thì ô tự nhảy sang Tiền mặt mà giữ nguyên số tiền. Bấm tiếp là ghi một
// khoản tiền mặt không ai cầm. Đã chọn Ví thì chỉ NGƯỜI mới đổi được hình thức.

const o = readFileSync(
  new URL("../app/(dashboard)/thu-ngan/ChiaHinhThuc.tsx", import.meta.url),
  "utf8",
);

test("đã chọn Ví mà ví hết → không thu được, nhắc chọn hình thức khác", () => {
  const kq = xemTraVi(0, 70_000, 0);
  assert.equal(kq.hopLe, false);
  assert.match(kq.nhac ?? "", /Ví của khách đã hết/);
  assert.match(kq.nhac ?? "", /Tiền mặt hoặc Chuyển khoản/);
});

test("ví thiếu, trả dư, vừa đủ", () => {
  assert.deepEqual(xemTraVi(50_000, 70_000, 0), {
    hopLe: false,
    nhac: "Ví còn 50.000đ — không đủ 70.000đ.",
  });
  assert.equal(xemTraVi(100_000, 80_000, 10_000).hopLe, false);
  assert.deepEqual(xemTraVi(70_000, 70_000, 0), { hopLe: true, nhac: null });
  // Trả một phần bằng ví: thiếu so với hoá đơn vẫn được.
  assert.deepEqual(xemTraVi(70_000, 50_000, -20_000), { hopLe: true, nhac: null });
});

test("số ví đổi không tự bỏ chọn Ví", () => {
  assert.doesNotMatch(o, /dungVi\s*&&\s*vi\b/);
  // Chip Ví còn trên màn khi đang chọn, dù ví về 0 — người thu thấy mình đang ở đâu.
  assert.match(o, /vi > 0 \|\| dungVi/);
});
