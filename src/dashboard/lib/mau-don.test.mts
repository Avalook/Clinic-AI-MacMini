import assert from "node:assert/strict";
import test from "node:test";

import { chuPhuMau, dongThemTuMau, type MauDon } from "./mau-don.ts";
import type { DongThuoc, MauThuoc } from "./phieu-kham.ts";

const mau: MauDon = {
  ma: "pho_bien_1",
  loai: "pho_bien",
  tieu_de: "Đơn hay dùng #1",
  ngay: null,
  so_lan: 12,
  so_dong_bo: 0,
  dong: [
    {
      drug_catalog_id: "a",
      drug_name_raw: "Tên cũ A",
      quantity: "2 hộp",
      dosage_instructions: "Uống — Ngày 2 lần sau ăn",
      caution: "Tránh rượu",
      cach_dung_ct: null,
      dvt_kho: "hộp",
    },
    {
      drug_catalog_id: "b",
      drug_name_raw: "Thuốc B",
      quantity: "10",
      dosage_instructions: "Đặt âm đạo tối",
      caution: null,
      cach_dung_ct: null,
      dvt_kho: "viên",
    },
  ],
};

const thuocA: MauThuoc = {
  ma: "kho:a",
  nhan_nguon: "A",
  brand: "",
  type: "Uống",
  dosage: "Mặc định danh mục",
  note: "",
  unit: "hộp",
  drug_catalog_id: "a",
  gia: 50_000,
  ten_kho: "Thuốc A 500mg",
  co_o_kho_quay: true,
};

test("mẫu → dòng mới: tên + giá theo kho hôm nay, số lượng + cách dùng theo đơn mẫu", () => {
  const [a, b] = dongThemTuMau(mau, [thuocA], []);
  assert.equal(a.id, null);
  assert.equal(a.ten_thuoc, "Thuốc A 500mg");
  assert.equal(a.don_gia, 50_000);
  assert.equal(a.so_luong, "2");
  assert.equal(a.don_vi, "hộp");
  assert.equal(a.duong_dung, "Uống");
  assert.equal(a.cach_dung, "Ngày 2 lần sau ăn");
  assert.equal(a.luu_y, "Tránh rượu");
  assert.equal(a.thanh_tien, null);
  // Không có trong ô chọn hôm nay → giữ tên đơn mẫu; "10" chưa ghi đơn vị → ĐVT kho.
  assert.equal(b.ten_thuoc, "Thuốc B");
  assert.equal(b.so_luong, "10");
  assert.equal(b.don_vi, "viên");
  assert.equal(b.cach_dung, "Đặt âm đạo tối");
});

test("thuốc đã có trong đơn thì không thêm lần nữa, không đè dòng đang gõ", () => {
  const dangCo = [{ drug_catalog_id: "a", so_luong: "5" } as DongThuoc];
  const ra = dongThemTuMau(mau, [thuocA], dangCo);
  assert.deepEqual(ra.map((d) => d.drug_catalog_id), ["b"]);
});

test("chữ phụ dưới tên mẫu", () => {
  assert.equal(chuPhuMau(mau, 90), "kê 12 lần / 90 ngày");
  assert.equal(
    chuPhuMau({ ...mau, loai: "gan_nhat", ngay: "05/12/2026", so_lan: null }, 90),
    "kê ngày 05/12/2026",
  );
});
