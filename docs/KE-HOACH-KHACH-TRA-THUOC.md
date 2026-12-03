# Kế hoạch: Khách trả thuốc ở Kho → Nhập thuốc (Mức 3) — CHỜ TUYỀN DUYỆT

Ngày 03/12/2026. Nguồn quyết định: hội thoại 03/12 với Tuyền (demo v3) và memory
`khach-tra-thuoc-o-nhap-thuoc-0312`.

## 1. Việc gì xảy ra với phòng khám

- Chỉ còn **một chỗ** ghi khách trả thuốc là **Kho thuốc → KHO → Nhập thuốc**. Ở đó có nút
  gạt "Nhà cung cấp | Khách trả thuốc" ngay chỗ nhãn Nhà cung cấp, mặc định là Nhà cung cấp.
- Bấm **Khách trả thuốc** thì mở một **popup nổi** gồm 3 bước:
  1. Tìm khách: SĐT, tên, mã khách.
  2. **Chỉnh sửa phiếu hoàn thuốc** — bảng Đơn · ngày | Thuốc | Lô | Đã giao | Tiền, rồi tới
     cột **Trả** và cột **Tiền trả lại**.
  3. **Nhập thuốc về:** Quầy hoặc Kho.
- Cuối popup có tổng tiền trả lại và các nút **Huỷ**, **Ghi nhận**, **🖨 In phiếu**.
  Nút In phiếu đứng riêng vì không phải ai cũng cần phiếu.
- Thuốc về **đúng lô đã giao** và **bán lại được ngay, như thuốc mới** — không còn bước
  "chờ kiểm".
- Lý do ghi sổ kho theo khuôn: "Khách A hoàn trả thuốc B 10 viên thuộc lô C, nhập lại lô C
  tại [quầy/kho] ngày 3/12."
- Tiền trả lại ghi vào **một sổ riêng, chưa trừ vào quỹ nào**. Vì vậy báo cáo cuối ngày
  chưa có khoản này, cho tới khi Tuyền chốt cách trừ (việc sau).
- **Phiếu nhập đã lưu** có nút gạt ở góc phải: "Nhà cung cấp | Khách trả thuốc". Chọn
  Khách trả thuốc thì hiện danh sách phiếu hoàn: mã phiếu `HT-…` · lúc · khách · đơn ·
  thuốc trả · tiền trả lại. (Tuyền 03/12)
- **Khách hàng → từng lượt khám:** lượt nào có thuốc bị trả thì thêm nút **"Phiếu hoàn
  thuốc"** cạnh "Hoá đơn thuốc" trong hàng "In PDF trả khách". Phiếu ghi: khách, lượt
  khám và đơn gốc, **giờ + ngày đến trả**, từng thuốc · lô · số trả · tiền, tổng trả lại,
  nhập về đâu, người nhận. Lượt không có lần trả thì không hiện nút. (Tuyền 03/12)
- Ô "Khách trả" ở màn Nhà thuốc **bị xoá**. Màn "Thuốc trả chờ kiểm" **bị xoá**.
- Khối **"Tiền mặt két"** trong Báo cáo cuối ngày **tắt hẳn**.

## 2. Số đo trên prod (chỉ đọc, 03/12)

| Bảng | Số dòng | Nghĩa |
|---|---|---|
| `drug_return` (khách trả kiểu cũ) | **0** | Đường cũ chưa ai dùng, gỡ không mất dữ liệu |
| `ket_tien_mat_ca` (két tiền mặt) | **1** | Giữ bảng và dòng này, chỉ gỡ code đọc/ghi |

Lệnh đã chạy (chỉ đọc): `docker exec clinicai_db psql -tAc "select … from drug_return group by 1; select count(*) from ket_tien_mat_ca"`.

## 3. Thiết kế

**Lõi dùng lại** (gỡ khỏi `pharmacy_service.py`, file đó quá trần, chỉ được giảm):

- Tìm DISPENSE gốc → lô đã giao.
- Chặn trả quá số đã giao (trigger `drug_return_guard` + kiểm ở service).
- Chặn khi đã hoàn tác giao.
- Quy đổi hộp/viên.

Các phần này chuyển sang module mới `src/clinicai/services/khach_tra_thuoc/`.

**Ghi một lần khách trả** — MỘT giao dịch DB:

1. `drug_return` một dòng. `drug_batch_id` = lô đã giao; FK bắt buộc trường này phải là lô gốc.
2. `inventory_txn RETURN_RECEIVED` vào lô gốc, lý do theo khuôn trên.
3. Đặt `disposition = 'BAN_LAI'` ngay, nên thuốc có lại trong "còn bán được" luôn.
4. Lô gốc ở chỗ khác chỗ Tuyền chọn (giao ở quầy, chọn Kho) → gọi **`kho_thuoc_service.chuyen_kho`**
   có sẵn, chuyển phần vừa nhận sang lô cùng mã ở nơi chọn. Lý do vẫn theo khuôn.
   Lý do dùng chuyển kho thay vì ghi thẳng vào lô ở kho: FK của `drug_return` buộc lô trả
   phải là lô đã xuất.
5. Bảng mới **`tien_hoan_thuoc`** (migration `20261203200000`) ghi tiền, **chỉ thêm
   dòng** (trigger chặn UPDATE/DELETE):
   - các cột `clinic_id`, `drug_return_id`, `phieu_kho_id`, `so_tien numeric(12,0)`,
     `tao_boi`, `tao_luc`;
   - hoàn tác = dòng tiền ÂM gắn phiếu hoàn tác (không có cột `huy_*` — luật 4);
   - chưa nối vào `payment_refund` hay báo cáo nào.

**Tiền trả lại**:

- Máy chủ tính theo đơn giá đã bán, có chia giảm giá theo tỷ lệ — tách hàm thuần từ
  `hoan_tien_service.py:385-402`, dùng chung, không viết bản thứ hai.
- Màn chỉ hiển thị số máy chủ trả về.

**Hoàn tác** (luật "mọi thao tác hoàn tác được"):

- Có nút "Hoàn tác khách trả" ở danh sách phiếu hoàn thuốc, bắt lý do.
- Bấm vào thì:
  - ghi dòng sổ kho đảo (trừ lại đúng lô, đúng nơi);
  - ghi phiếu HOAN mới (`hoan_tac_cua`) + dòng tiền âm ở `tien_hoan_thuoc`.
- Không xoá, không sửa bản cũ.
- Thuốc đã bán mất thì chặn, báo 409 bằng câu tiếng Việt.

**API mới** (có `response_model`, trả cờ tính sẵn cho màn):

- `GET  /pharmacy/khach-tra/don?q=` — đơn thuốc đã giao của khách. Mỗi dòng có:
  lô, đã giao, đã trả, còn trả được, tiền, đơn giá trả.
- `POST /pharmacy/khach-tra/ghi` — có Idempotency-Key.
- `POST /pharmacy/khach-tra/hoan-tac`.
- `GET  /pharmacy/khach-tra/phieu?visit_id=` hoặc `?id=` — dữ liệu phiếu hoàn. Cùng một
  hàm phục vụ nút 🖨 trong popup và nút "Phiếu hoàn thuốc" theo lượt khám. Trang in mới
  `/print/phieu-hoan-thuoc/[visit_id]`, mẫu giống `/print/hoa-don-thuoc`.
- `GET  /pharmacy/khach-tra/danh-sach` — danh sách phiếu hoàn cho nút gạt ở "Phiếu nhập đã
  lưu". Mã phiếu `HT-<cơ sở>-<số>` theo cách đánh số phiếu nhập `PN-…` đang có.
- Lượt khám trả cờ `co_phieu_hoan` để màn Khách hàng biết có hiện nút hay không (màn không
  tự suy).

## 4. Đường cũ → xử lý (luật 2)

| Đường cũ | Xử lý |
|---|---|
| `POST /pharmacy/khach-tra` + `PharmacyService.khach_tra_thuoc` + `_hoan_phan_tra` (hoàn thẳng vào hoá đơn, `GIU_LAI` → nợ) | Xoá. Lõi lô/chặn chuyển sang module mới |
| `DongThuoc.tsx:626-716` ô "Khách trả" + proxy `khach-tra` cũ | Xoá |
| Màn `ThuocTraChoKiem.tsx`, `thuoc_tra_cho_kiem`, `xu_ly_thuoc_tra` | Xoá. Thuốc trả bán lại ngay. Cột `disposition` giữ, không migration xoá cột |
| Sự kiện `medicine.returned` → nợ `TRA_THUOC` (`so_no_service.py:75`) | Gỡ nhánh nợ trả thuốc và gỡ hẳn sự kiện `medicine.returned` khỏi danh mục (không còn nơi phát). Đường mới không thêm sự kiện (chưa ai nghe) — chỉ ghi nhật ký `pharmacy.khach_tra_thuoc` / `pharmacy.khach_tra_thuoc_hoan_tac` |
| `KhoiKetTienMat.tsx`, `KetTienMatNgay`, `ket_tien_mat_service.py`, cửa `reports.py:222-250`, nhánh đọc két trong `bao_cao_cuoi_ngay_service.py` (~1360-1523), `"ket_tien_mat_ca"` trong `RealtimeRefresher.tsx` | Xoá code. **Giữ bảng `ket_tien_mat_ca` và 1 dòng dữ liệu.** Ảnh chụp chốt ca cũ có `ket_tien_mat` thì màn bỏ qua |

Vật tư trả lại (`thu-ngan/HoanTien.tsx`, `vat_tu_ban_service.py`) **không đụng** — đó là
đường khác.

## 5. Chia PR (mỗi PR một nhánh, gom đợt lên staging)

> **Đã đổi 03/12:** Tuyền chốt làm A + B + C trong **một PR duy nhất** ("cho cùng 1 PR
> duy nhất thôi") — vượt ngưỡng ~400 dòng là chủ ý, ghi trong thân PR.

| PR | Mức | Gồm | Migration |
|---|---|---|---|
| **A** Tắt Tiền mặt két | 2 | Xoá code ở mục 4 dòng cuối + test liên quan | Không |
| **B** Lõi khách trả mới | 3 | Module `khach_tra_thuoc/`, bảng `tien_hoan_thuoc`, 4 API, hoàn tác; xoá đường cũ ở backend (router, service, nhánh nợ, chờ kiểm) | Có, 1 tệp |
| **C** Popup ở Nhập thuốc | 2 | `KhachTraThuoc.tsx` (mới, ≤ 400 dòng), nút gạt trong `PhieuNhap.tsx` (đang ở trần 424 — phải gọt bù cho đủ chỗ), nút gạt lọc ở "Phiếu nhập đã lưu", trang in phiếu hoàn, nút "Phiếu hoàn thuốc" ở `customers/ThanhLuotKham.tsx`, xoá ô Khách trả ở `DongThuoc.tsx`, xoá màn chờ kiểm, sửa `SITEMAP.md` | Không |

- A độc lập, làm song song được.
- C cần B.
- B + C lên staging **cùng một đợt**. Lý do: B gỡ API cũ mà màn cũ còn gọi, tách hai đợt
  thì giữa chừng màn cũ hỏng.

## 6. Ca biên (viết test TRƯỚC khi code)

1. Trả đúng số đã giao → được. Trả quá → 409 câu tiếng Việt. Hai người cùng trả một dòng
   chen nhau → một người thắng (test tranh chấp bằng hai kết nối, không `sleep`).
2. Đơn đã hoàn tác giao → không hiện / không trả được.
3. Lô giao ở quầy, chọn **Quầy** → tồn lô quầy tăng đúng. Chọn **Kho** → lô cùng mã ở kho
   tăng, lô quầy không đổi; sổ kho có dòng nhận và dòng chuyển, lý do đúng khuôn.
4. Hộp/viên: giao 1 hộp (10 viên), trả 4 viên → quy đổi đúng, tiền đúng.
5. Đơn có giảm giá → tiền trả lại đã trừ giảm giá theo tỷ lệ. Hai lần trả cộng lại không
   vượt tiền dòng.
6. Thuốc trả về bán được ngay: "còn bán được" tăng ngay sau khi ghi.
7. Hoàn tác → kho và sổ tiền về như trước. Hoàn tác khi thuốc đã bán mất → 409.
8. Gõ số rác / số âm / 0 → 422, không 500.
9. Báo cáo cuối ngày không còn khối Tiền mặt két; ảnh chụp chốt ca cũ vẫn mở được.
10. Test đếm: không còn cửa `/pharmacy/khach-tra` cũ, không còn `ThuocTraChoKiem`.

Thử ngược bắt buộc cho ca 1, 3, 6.

## 7. Kịch bản bấm thử (staging, người thật)

1. Nhà thuốc: bán + giao một đơn 2 thuốc cho khách DEMO (một thuốc có giảm giá).
2. Kho → Nhập thuốc: nút đang ở **Nhà cung cấp**. Bấm **Khách trả thuốc** → popup mở,
   phiếu nhập bên dưới không đổi.
3. Tìm khách theo SĐT → thấy đơn vừa giao, đúng lô, đúng số đã giao, đúng tiền.
4. Tick 1 thuốc, gõ số trả lớn hơn số đã giao → báo đỏ. Sửa về số đúng → Tiền trả lại hiện
   ngay, câu Lý do đúng khuôn.
5. Chọn **Kho** → **Ghi nhận**. Bấm 🖨 → phiếu in có khách, thuốc, lô, số, tiền, ngày.
6. Kho → Thuốc trong kho: lô cùng mã ở kho tăng đúng số. Theo dõi thuốc: hai dòng sổ có
   lý do đúng.
7. Hoàn tác lần trả đó → kho về như cũ.
8. Phiếu nhập đã lưu → gạt **Khách trả thuốc** → thấy phiếu `HT-…` vừa ghi. Gạt lại Nhà
   cung cấp → danh sách cũ như trước.
9. Khách hàng → DEMO → lượt khám có đơn đó → nút **Phiếu hoàn thuốc** → phiếu có giờ, ngày
   đến trả, thuốc, lô, tiền. Lượt khác của khách không có nút này.
10. Màn Nhà thuốc không còn ô Khách trả. Báo cáo cuối ngày không còn khối Tiền mặt két.
11. Điện thoại (375): popup cuộn được, nút không bị che.

## 8. Rủi ro còn lại

- Tiền trả lại **chưa trừ** vào thực thu hay quỹ nào → nếu nhân viên đưa tiền mặt cho
  khách, báo cáo cuối ngày sẽ lệch đúng số đó cho tới khi chốt cách trừ. Đây là chủ ý của
  Tuyền (03/12), ghi lại để không ai tưởng là lỗi.
- Gỡ chờ kiểm nghĩa là thuốc khách trả (kể cả đã mở hộp) bán lại ngay — người nhận phải tự
  nhìn trước khi bấm Ghi nhận.
- `PhieuNhap.tsx` ở trần kích thước: thêm nút gạt phải gọt bù trong cùng PR.

## 9. Chưa làm trong kế hoạch này

- Trừ tiền trả lại vào báo cáo / quỹ.
- "Nhập thuốc ở quầy" ngoài việc khách trả (nhà cung cấp giao thẳng ra quầy) — chờ Tuyền
  nói rõ nếu cần.
