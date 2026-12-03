// Tiền mặt két đã TẮT HẲN (Tuyền 03/12/2026: phòng khám không dùng). Bảng
// `ket_tien_mat_ca` và dữ liệu vẫn giữ trong DB, chỉ gỡ code — đừng gắn lại khối
// két vào báo cáo cuối ngày.
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";

const cuoiNgay = readFileSync(
  new URL("../app/(dashboard)/reports/CuoiNgay.tsx", import.meta.url),
  "utf8",
);

test("báo cáo cuối ngày không còn khối Tiền mặt két", () => {
  assert.doesNotMatch(cuoiNgay, /KhoiKetTienMat|KetTienMatNgay|ket_tien_mat/);
});

test("component và route chuyển tiếp của két đã xoá", () => {
  assert.equal(existsSync(new URL("../app/(dashboard)/reports/KhoiKetTienMat.tsx", import.meta.url)), false);
  assert.equal(existsSync(new URL("../app/api/reports/ket-tien-mat/route.ts", import.meta.url)), false);
});
