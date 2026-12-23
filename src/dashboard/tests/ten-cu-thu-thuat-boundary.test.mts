// ĐỔI TÊN DỊCH VỤ (Tuyền 18/12/2026): máy chủ gửi `ten_cu` cho thủ thuật, nhưng
// `nhomThuThuat` dựng lại từng mục — cột mới phải được chép, không thì ô
// "＋ Thủ thuật đã làm" ở bàn khám không tìm được bằng tên cũ và không hiện
// "Trước đây: …" (soát PR2 bắt: cột từng rơi ở đây, màn luôn thấy undefined).
// Đi qua hàm thuần thật (nhomThuThuat → danhSachThuThuatBanKham), không đọc mã nguồn.

import assert from "node:assert/strict";
import test from "node:test";
import { danhSachThuThuatBanKham, nhomThuThuat, type ThuThuatNguon } from "../lib/phieu-kham.ts";

const LASER: ThuThuatNguon = {
  ma: "dieu_tri:DV_LASER",
  nhan: "Laser tiền đình",
  nhom: "Điều trị",
  form_id_ket_qua: null,
  service_code: "DV_LASER",
  ten_dich_vu: "Laser tiền đình",
  ten_cu: "Laser âm hộ; Laser AH",
};

test("nhomThuThuat giữ ten_cu → ô thủ thuật bàn khám tìm được bằng tên cũ (không dấu)", () => {
  const r = nhomThuThuat([LASER]);
  assert.equal(r[0].muc[0].ten_cu, "Laser âm hộ; Laser AH");
  assert.deepEqual(
    danhSachThuThuatBanKham(r, "laser am ho").map((m) => m.service_code),
    ["DV_LASER"],
  );
  // Tên thứ hai trong chuỗi tên cũ cũng tìm được.
  assert.deepEqual(
    danhSachThuThuatBanKham(r, "laser ah").map((m) => m.service_code),
    ["DV_LASER"],
  );
});

test("máy chủ bản cũ không gửi ten_cu → null, không vỡ", () => {
  const r = nhomThuThuat([{ ...LASER, ten_cu: undefined }]);
  assert.equal(r[0].muc[0].ten_cu, null);
  assert.deepEqual(danhSachThuThuatBanKham(r, "laser am ho"), []);
});
