// Đổi khách ở màn Đặt lịch thì ghi chú / người giới thiệu / kênh đặt của khách
// trước không đi theo sang khách sau (dựng lại 22/12/2026: gói đặt lịch mang mã
// khách mới + ghi chú khách cũ; người giới thiệu còn ghi đè vào hồ sơ khách mới).
//
// Chạy CHÍNH thân hàm `chonKhach` với các ô giả, không chỉ soi chữ: sửa hàm mà
// đổi hành vi là bài này đỏ.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const hub = readFileSync(
  new URL("../app/(dashboard)/appointments/BookingHub.tsx", import.meta.url),
  "utf8",
);

type O = Record<string, unknown>;

/** Trạng thái màn sau khi bấm chọn `id`. `setNote("")` → ô `Note`. */
function bamChon(id: string | null, truoc: O): O {
  const than = hub.match(/function chonKhach\(id: string \| null\) \{([\s\S]*?)\n {2}\}/)?.[1];
  assert.ok(than, "không thấy hàm chonKhach");
  const o: O = { ...truoc };
  const man = new Proxy(o, {
    has: () => true,
    get: (_, ten) => {
      if (typeof ten !== "string") return undefined;
      if (ten === "id") return id;
      if (ten === "selectedPatientId") return truoc.SelectedPatientId;
      if (ten.startsWith("set")) return (v: unknown) => void (o[ten.slice(3)] = v);
      return hub.match(new RegExp(`const ${ten} = "([^"]+)"`))?.[1];
    },
  });
  new Function("man", `with (man) {${than}}`)(man);
  return o;
}

const DANG_DAT_CHO_AN: O = {
  SelectedPatientId: "an",
  Note: "Ghi chú của An",
  KenhDat: "REFERRAL",
  GioiThieu: "Người giới thiệu An",
  SelectedServiceId: "dv1",
  SelectedSlot: "BS Mô Phỏng 18:00",
};

test("đổi sang khách khác (hoặc Hủy chọn) thì ô của khách trước trống", () => {
  for (const sang of ["binh", null]) {
    const s = bamChon(sang, DANG_DAT_CHO_AN);
    assert.equal(s.SelectedPatientId, sang);
    assert.equal(s.Note, "");
    assert.equal(s.GioiThieu, "");
    assert.equal(s.KenhDat, "DIEN_THOAI");
  }
});

test("đổi khách vẫn giữ dịch vụ, bác sĩ, giờ", () => {
  const s = bamChon("binh", DANG_DAT_CHO_AN);
  assert.equal(s.SelectedServiceId, "dv1");
  assert.equal(s.SelectedSlot, "BS Mô Phỏng 18:00");
});

test("bấm lại chính khách đang chọn, hay gõ trước rồi mới chọn, thì không mất chữ", () => {
  assert.equal(bamChon("an", DANG_DAT_CHO_AN).Note, "Ghi chú của An");
  const chuaChon = { ...DANG_DAT_CHO_AN, SelectedPatientId: null };
  assert.equal(bamChon("an", chuaChon).Note, "Ghi chú của An");
});

test("mọi lối đổi khách đi qua chonKhach", () => {
  assert.equal(hub.match(/setSelectedPatientId\(/g)?.length, 1);
});
