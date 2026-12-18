// Dòng chỉ định ở quầy thu, thẻ chỉ định bàn khám, Điều phối ca hiện TÊN HIỆN
// HÀNH + "(trước đây: tên lúc chỉ định)" — máy chủ tính `ten_truoc_day`
// (`dich_vu_ten.ten_cho_man`), màn chỉ vẽ. Bấm staging 18/12/2026: đổi tên
// giữa ngày thì cùng một dịch vụ mang hai tên, không có "trước đây".
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const doc = (p: string) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");

const MAN = [
  "app/(dashboard)/thu-ngan/HoaDonMot.tsx",
  "app/(dashboard)/_lam-viec/phieu-kham/KetQuaChiDinh.tsx",
  "app/(dashboard)/truong-ca/ChiDinhCuaBacSi.tsx",
];

for (const p of MAN) {
  test(`${p} vẽ "(trước đây: …)" từ ten_truoc_day máy chủ trả`, () => {
    const s = doc(p);
    assert.match(s, /ten_truoc_day\?: string \| null;|ten_truoc_day \?/);
    assert.match(s, /\(trước đây: \{[a-zA-Z]+\.ten_truoc_day\}\)/);
  });
}

test("thẻ chỉ định bàn khám: tên chính là tên hiện hành, không phải tên chụp", () => {
  const s = doc("app/(dashboard)/_lam-viec/phieu-kham/KetQuaChiDinh.tsx");
  assert.match(s, /const ten = d\.ten_hien_hanh \|\| d\.ten_hien_thi;/);
  assert.match(s, /<span className="font-semibold text-ink">\{ten\}<\/span>/);
  assert.doesNotMatch(s, /font-semibold text-ink">\{d\.ten_hien_thi\}/);
});
