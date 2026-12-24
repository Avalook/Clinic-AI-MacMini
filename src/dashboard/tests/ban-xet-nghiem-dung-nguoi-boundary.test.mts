// Bàn xét nghiệm: khách đang mở rời danh sách (bỏ chỉ định, đổi tình trạng khi đang
// lọc) thì khung không nhảy sang khách khác — nhảy là lấy mẫu / nhận kết quả nhầm
// người, và mã ống vừa cấp nằm dưới tên người khác (dựng lại 24/12/2026).
//
// Chạy CHÍNH đoạn chọn khách của màn với dữ liệu giả, không chỉ soi chữ.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import ts from "typescript";

const doc = (tep: string) =>
  readFileSync(new URL(`../app/(dashboard)/ban-xet-nghiem/${tep}`, import.meta.url), "utf8");
const man = doc("BanXetNghiem.tsx");
const khungMa = doc("KhungMauMoi.tsx");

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
  assert.match(boChon, /setMauMoi\(\{\}\)/);
  assert.match(man, /setDoiTac\(d\);\s+boChon\(\);/);
  // Lọc mà khách đang mở vẫn thuộc nhóm ấy thì giữ nguyên khách.
  assert.match(man, /if \(l && dang && !viecCua\(dang\)\.some\(\(v\) => v\.trang_thai\.ma === l\)\) boChon\(\);/);
});

/** Chạy hàm lấy mẫu của màn khi đang mở `dang`; trả các chữ và mã nó ghi ra. */
async function layMau(
  dang: { khoa: string; ten: string },
  traLoi: { ok: boolean; status: number; json: () => Promise<unknown> },
  mauMoi: Record<string, unknown> = {},
  loi: Record<string, { cau: string; ids: string[] } | null> = {},
) {
  const doan = man.match(/async function layMau\([\s\S]*?\n {2}\}/)?.[0];
  assert.ok(doan, "không thấy hàm lấy mẫu");
  const ghi = { mauMoi, loi, bao: null as string | null };
  await new Function(
    "dang", "fetch", "setLoi", "setGop", "setMauMoi", "xong", "loiDocDuoc",
    `${ts.transpile(doan, { target: ts.ScriptTarget.ES2022 })}\nreturn layMau(["o1"]);`,
  )(
    dang,
    async () => traLoi,
    (v: unknown) => (ghi.loi = typeof v === "function" ? v(ghi.loi) : (v ?? {})),
    () => {},
    (v: unknown) => (ghi.mauMoi = typeof v === "function" ? v(ghi.mauMoi) : v),
    async (c: string) => (ghi.bao = c),
    (_d: unknown, c: string) => c,
  );
  return ghi;
}
const BINH_THAT = { khoa: "binh", ten: "Mô Phỏng Bình" };

test("mã ống về muộn: gắn với người vừa lấy mẫu, không đè mã của khách khác", async () => {
  const cuaAn = { ma: "ONG-AN", hen: null, ten: "Mô Phỏng An" };
  const kq = await layMau(
    BINH_THAT,
    { ok: true, status: 200, json: async () => ({ ma_mau: "ONG-BINH", hen_tra_ngay: null }) },
    { an: cuaAn },
  );
  assert.deepEqual(kq.mauMoi, { an: cuaAn, binh: { ma: "ONG-BINH", hen: null, ten: "Mô Phỏng Bình" } });
  assert.match(kq.bao ?? "", /Mô Phỏng Bình.*ONG-BINH/);
  // Khung mã chỉ vẽ mã của đúng khách đang mở, và luôn ghi tên người ấy.
  assert.match(man, /chon && mauMoi\[chon\] \? <KhungMauMoi \{\.\.\.mauMoi\[chon\]\} \/>/);
  assert.match(khungMa, /Mã ống của \{ten\} — viết \/ dán lên ống/);
});

const HONG = { ok: false, status: 500, json: async () => null };
const DUOC = { ok: true, status: 200, json: async () => ({ ma_mau: "ONG-AN", hen_tra_ngay: null }) };

test("lấy mẫu hỏng: câu lỗi ghi tên người, vì có thể đang xem khách khác", async () => {
  const kq = await layMau(BINH_THAT, HONG);
  assert.deepEqual(kq.mauMoi, {});
  assert.match(kq.loi.binh?.cau ?? "", /^Mô Phỏng Bình: /);
  assert.deepEqual(kq.loi.binh?.ids, ["o1"]);
});

test("Bình lấy mẫu hỏng, An xong ngay sau: câu lỗi của Bình còn đó", async () => {
  const cu = (await layMau(BINH_THAT, HONG)).loi;
  const sau = await layMau({ khoa: "an", ten: "Mô Phỏng An" }, DUOC, {}, cu);
  assert.match(sau.loi.binh?.cau ?? "", /^Mô Phỏng Bình: /);
  // An cũng hỏng thì hai câu cùng còn; Bình lấy lại được thì câu của Bình mới hết.
  const caHai = (await layMau({ khoa: "an", ten: "Mô Phỏng An" }, HONG, {}, cu)).loi;
  assert.match(caHai.binh?.cau ?? "", /^Mô Phỏng Bình: /);
  assert.match(caHai.an?.cau ?? "", /^Mô Phỏng An: /);
  assert.equal((await layMau(BINH_THAT, DUOC, {}, caHai)).loi.binh ?? null, null);
  // Việc khác xong (thu hộ, tải kết quả) không xoá câu lỗi lấy mẫu của ai.
  const xong = man.match(/async function xong\([\s\S]*?\n {2}\}/)?.[0] ?? "";
  assert.match(xong, /setBao\(cau\)/);
  assert.doesNotMatch(xong, /setLoi/);
});

test("câu lỗi tự hết khi máy chủ báo mẫu ấy không còn chờ lấy", () => {
  const doan = khungMa.match(/export function conLoi\([\s\S]*?\n\}/)?.[0];
  assert.ok(doan, "không thấy hàm lọc câu lỗi");
  const conLoi = new Function(
    `${ts.transpile(doan.replace("export ", ""), { target: ts.ScriptTarget.ES2022 })}\nreturn conLoi;`,
  )() as (loi: unknown, theoId: Map<string, unknown>) => { cau: string }[];
  const loi = { binh: { cau: "Bình", ids: ["o1", "o2"] }, an: null };
  const viec = (lay_mau: boolean) => ({ nut: { lay_mau } });
  assert.equal(conLoi(loi, new Map([["o1", viec(true)], ["o2", viec(false)]])).length, 1);
  assert.equal(conLoi(loi, new Map([["o1", viec(false)], ["o2", viec(false)]])).length, 0);
  // Không thấy việc ấy trên bàn (ngày khác, đang tải) thì chưa đủ căn cứ để giấu.
  assert.equal(conLoi(loi, new Map([["o2", viec(false)]])).length, 1);
});
