import assert from "node:assert/strict";
import test from "node:test";

import { bamNutKho, chuPhuMau, donTheoMau, mauDangKhop, type MauDon } from "./mau-don.ts";

test("bấm nút kho khi đơn đang là một mẫu: đơn về trống + mở kho; đơn tự kê: chỉ mở/đóng", () => {
  assert.deepEqual(bamNutKho("pho_bien_1", false), { xoaDon: true, mo: true });
  assert.deepEqual(bamNutKho("gan_nhat", true), { xoaDon: true, mo: true });
  assert.deepEqual(bamNutKho(null, false), { xoaDon: false, mo: true });
  assert.deepEqual(bamNutKho(null, true), { xoaDon: false, mo: false });
});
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
  const [a, b] = donTheoMau(mau, [thuocA], []);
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

test("bấm mẫu = đơn chuyển hẳn thành mẫu: thuốc ngoài mẫu (kể cả tự thêm) bị bỏ", () => {
  const tuThem = { id: "r9", drug_catalog_id: "z", so_luong: "1" } as DongThuoc;
  const ra = donTheoMau(mau, [thuocA], [tuThem]);
  assert.deepEqual(
    ra.map((d) => d.drug_catalog_id),
    ["a", "b"],
  );
});

test("thuốc có cả trong đơn lẫn mẫu: giữ id dòng, số lượng + cách dùng theo MẪU", () => {
  // Staging 09/12: Đơn gần nhất (Femoston 1 hộp) → Phổ biến 1 (Femoston 2 hộp) mà đơn
  // còn 1 hộp — đơn không "chuyển hẳn" thành mẫu.
  const dangCo = { id: "r1", drug_catalog_id: "a", so_luong: "5", cach_dung: "cũ" } as DongThuoc;
  const [a, b] = donTheoMau(mau, [thuocA], [dangCo]);
  const moi = donTheoMau(mau, [thuocA], [])[0];
  assert.equal(a.id, "r1");
  assert.deepEqual({ ...a, id: null }, moi);
  assert.equal(b.id, null);
});

test("chọn mẫu 1 rồi mẫu 2 = đúng mẫu 2, không cộng dồn", () => {
  const mau2: MauDon = { ...mau, ma: "pho_bien_2", dong: [mau.dong[1]] };
  const sau1 = donTheoMau(mau, [thuocA], []);
  const sau2 = donTheoMau(mau2, [thuocA], sau1);
  assert.deepEqual(
    sau2.map((d) => d.drug_catalog_id),
    ["b"],
  );
  assert.equal(mauDangKhop([mau, mau2], sau2), "pho_bien_2");
});

test("nút đang chọn tính từ đơn: thêm / bỏ một thuốc tay thì không còn khớp mẫu nào", () => {
  const don = donTheoMau(mau, [thuocA], []);
  assert.equal(mauDangKhop([mau], don), "pho_bien_1");
  assert.equal(mauDangKhop([mau], don.slice(1)), null);
  assert.equal(mauDangKhop([mau], [...don, { drug_catalog_id: "z" } as DongThuoc]), null);
  assert.equal(mauDangKhop([mau], []), null);
});

test("chữ phụ dưới tên nút: chỉ Đơn gần nhất có, Phổ biến không", () => {
  assert.equal(chuPhuMau(mau), null);
  assert.equal(
    chuPhuMau({ ...mau, loai: "gan_nhat", ngay: "05/12/2026", so_lan: null }),
    "kê 05/12/2026",
  );
});
