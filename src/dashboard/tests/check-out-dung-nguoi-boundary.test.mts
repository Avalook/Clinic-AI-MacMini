// Màn Check-out: lý do, khung ghi nợ và nút đóng luôn thuộc ĐÚNG khách đang hiện
// (dựng lại 24/12/2026: lý do của khách trước gửi kèm lượt khách sau; máy khác
// đóng lượt đang xem thì khung nhảy sang người đầu danh sách).
//
// Chạy CHÍNH đoạn chọn khách của màn với dữ liệu giả, không chỉ soi chữ.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const man = readFileSync(
  new URL("../app/(dashboard)/reception/checkout/CheckoutBoard.tsx", import.meta.url),
  "utf8",
);

type Luot = { visit_id: string };
type LyDo = { luot: string; chu: string } | null;
const AN = { visit_id: "an" };
const BINH = { visit_id: "binh" };
const CHI = { visit_id: "chi" };

/** Một lượt vẽ: khách trên khung, chữ trong ô lý do, khách được ghim sau đó. */
function ve(dangChon: string | null, hienThi: Luot[], lyDo: LyDo = null) {
  const doan = man.match(/const chon =[\s\S]*?(?=\n\n {2}const TABS)/)?.[0];
  assert.ok(doan, "không thấy đoạn chọn khách");
  let ghim = dangChon;
  const kq = new Function(
    "dangChon", "hienThi", "lyDo", "setDangChon",
    `${doan}\nreturn { chon, reason: typeof reason === "undefined" ? "(chung cả màn)" : reason };`,
  )(dangChon, hienThi, lyDo, (v: string | null) => (ghim = v)) as {
    chon: Luot | null;
    reason: string;
  };
  return { khach: kq.chon?.visit_id ?? null, reason: kq.reason, ghim };
}

test("mở màn: hiện người đầu danh sách và ghim luôn người ấy", () => {
  const s = ve(null, [AN, BINH, CHI]);
  assert.equal(s.khach, "an");
  assert.equal(s.ghim, "an");
});

test("khách đang xem rời danh sách thì khung trống, không nhảy sang người khác", () => {
  const s = ve("chi", [AN, BINH]);
  assert.equal(s.khach, null);
  assert.equal(s.ghim, "chi");
});

test("gõ tìm người khác rồi xoá ô tìm: về đúng khách đang xem, còn nguyên chữ", () => {
  const lyDo = { luot: "chi", chu: "Chi mệt" };
  const luc = ve("chi", [BINH], lyDo);
  assert.deepEqual([luc.khach, luc.reason], [null, ""]);
  const sau = ve(luc.ghim, [AN, BINH, CHI], lyDo);
  assert.deepEqual([sau.khach, sau.reason], ["chi", "Chi mệt"]);
});

test("lý do chỉ hiện (và gửi) cho đúng lượt đã gõ", () => {
  const lyDo = { luot: "an", chu: "An mệt, xin về" };
  assert.equal(ve("chi", [AN, BINH, CHI], lyDo).reason, "");
  assert.equal(ve("an", [AN, BINH, CHI], lyDo).reason, "An mệt, xin về");
  assert.match(man, /setLyDo\(\{ luot: chon\.visit_id, chu: e\.target\.value \}\)/);
});

test("tự đóng xong cũng không tự chọn khách khác", () => {
  assert.doesNotMatch(man, /setDangChon\(null\)/);
});

test("khung ghi nợ / giữ tiền thừa dựng lại theo từng lượt", () => {
  assert.match(man, /<KhoanNoKhiVe\s+key=\{chon\.visit_id\}/);
});
