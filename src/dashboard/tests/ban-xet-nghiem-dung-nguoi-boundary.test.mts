// Bàn xét nghiệm: khách đang mở rời danh sách (bỏ chỉ định, đổi tình trạng khi đang
// lọc) thì khung không nhảy sang khách khác — nhảy là lấy mẫu / nhận kết quả nhầm
// người, và mã ống vừa cấp nằm dưới tên người khác (dựng lại 24/12/2026).
//
// Chạy CHÍNH đoạn chọn khách của màn với dữ liệu giả, không chỉ soi chữ.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const man = readFileSync(
  new URL("../app/(dashboard)/ban-xet-nghiem/BanXetNghiem.tsx", import.meta.url),
  "utf8",
);

const AN = { khoa: "an" };
const BINH = { khoa: "binh" };

/** Một lượt vẽ: khách trên khung và khách được ghim sau lượt vẽ ấy. */
function ve(chon: string | null, dsKhach: { khoa: string }[]) {
  const doan = man.match(/const dang = [\s\S]*?(?=\n {2}const viecDang)/)?.[0];
  assert.ok(doan, "không thấy đoạn chọn khách");
  let ghim = chon;
  const dang = new Function("chon", "dsKhach", "setChon", `${doan}\nreturn dang;`)(
    chon,
    dsKhach,
    (v: string) => (ghim = v),
  ) as { khoa: string } | null;
  return { khach: dang?.khoa ?? null, ghim };
}

test("mở bàn: hiện người đầu danh sách và ghim luôn người ấy", () => {
  assert.deepEqual(ve(null, [AN, BINH]), { khach: "an", ghim: "an" });
  // Người mới chen lên đầu: vẫn đúng khách đang mở.
  assert.equal(ve("binh", [AN, BINH]).khach, "binh");
});

test("khách đang mở rời danh sách: khung trống, không nhảy sang người khác", () => {
  assert.deepEqual(ve("binh", [AN]), { khach: null, ghim: "binh" });
  assert.match(man, /chon && !dang && dsKhach\.length/);
  assert.match(man, /Khách vừa xem không có trong danh sách đang hiện — chọn khách ở danh sách/);
});

test("người bấm tự đổi đối tác / tình trạng: mã ống vừa cấp không ở lại dưới tên khách khác", () => {
  const boChon = man.match(/function boChon\(\) \{[\s\S]*?\n {2}\}/)?.[0] ?? "";
  assert.match(boChon, /setChon\(null\)/);
  assert.match(boChon, /setMauMoi\(null\)/);
  assert.match(man, /setDoiTac\(d\);\s+boChon\(\);/);
  // Lọc mà khách đang mở vẫn thuộc nhóm ấy thì giữ nguyên khách.
  assert.match(man, /if \(l && dang && !viecCua\(dang\)\.some\(\(v\) => v\.trang_thai\.ma === l\)\) boChon\(\);/);
});
