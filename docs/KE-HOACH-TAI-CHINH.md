# KẾ HOẠCH — Khối tài chính ở tầng code (bản tổng thể, 21/12/2026)

Mức 3 (tiền, migration, đổi màn). Tuyền duyệt 21/12 ("ok giờ code thôi") — chặng 0 đã viết.
Nguồn: lý thuyết anh Quang (nguyenlytaichinh), concept 0.1 (`01_Concept_Tai_chinh_Avalix.md`),
Excel "Thống kê cuối ngày" của khách, các câu Tuyền chốt 17/12, và code `main` @4e2f4efc
(ba bản đồ đọc code 21/12: bảng, đường ghi, đường đọc — mỗi khẳng định ở đây có tệp:dòng).

---

## 0. Một trang để hiểu cả khối

Tài chính trả lời **ba câu hỏi khác nhau**, mỗi câu một sổ:

| Nhánh | Câu hỏi | Sổ (sự việc, chỉ thêm dòng) | Hôm nay |
|---|---|---|---|
| **Dòng tiền** | Tiền thật vào, ra bao nhiêu, bằng gì, ở quầy nào | `payment_cycle`, `payment_cycle_phan`, `payment_cycle_doi_hinh_thuc`, `payment_refund(_line)` | Có, nhưng 6 hàm đọc khác luật nhau |
| **Doanh thu** | Phòng khám tạo ra bao nhiêu giá trị | `so_doanh_thu` (MỚI) | Không có — đang lấy tiền thu làm doanh thu |
| **Nghĩa vụ** | Ai còn nợ ai: ví khách, tiền nhận trước, chờ hoàn, khách nợ | `so_nghia_vu` (MỚI) | Nửa vời: sổ nợ hai chiều + tiền thừa + giữ lại, 4 chỗ tính |

Ba nhánh **buộc vào nhau bằng một phương trình**, đúng cho mọi ngày, mọi khách:

```
Thực thu ròng  =  Doanh thu thuần  −  Nợ đã xoá  +  Δ(ví + nhận trước + chờ hoàn)  −  Δ(khách nợ)
```

"Nợ đã xoá" bằng 0 cho tới khi quản lý xoá một khoản nợ (M14, mục 4.6).

Kịch bản chị A (lý thuyết chương 4): thu 2.700k, hoàn 400k → thực thu 2.300k = doanh thu 1.800k
+ ví 500k. Phương trình này thành **bài test và bộ canh gác chạy mỗi ngày**: lệch = có đường ghi
tiền nào đó đang sai. Đây là cách cả nhóm (và chị PM) kiểm được khối tiền mà không cần đọc code.

Mọi màn có số tiền (báo cáo cuối ngày, danh sách hoá đơn, lịch sử quầy, xuất MISA, chốt ca, trang
chủ) chỉ gọi **một lớp đọc** `services/tai_chinh/doc/` — mỗi câu hỏi đúng một hàm (luật 1).

```
 Sự việc (đã có)                          Sổ                       Lớp đọc (một hàm/câu)     Màn
 service.completed / undone  ─┐
 payment.*_collected / undone ─┼─► consumer so_doanh_thu ─► doanh_thu()  ─┐
 payment.refunded            ─┤                                           ├─► can()  ─► Báo cáo, Hoá đơn,
 service_order.cancelled ... ─┼─► consumer so_nghia_vu  ─► nghia_vu()  ─┤            Quầy, MISA, Chốt ca,
 khách trả thuốc (MỚI sự kiện)┘                                           │            canh gác hằng ngày
 payment_cycle / refund  ──────────────────────────────► dong_tien()  ─┘
```

---

## 1. Đã chốt — không đổi nếu Tuyền chưa nói lại

| # | Câu | Chốt | Ngày |
|---|---|---|---|
| T1 | Doanh thu thuốc | Ghi **lúc thu** (thu = giao từ 16/11, `tu_giao_khi_thu.py`) | 17/12 |
| T2 | Liệu trình | Trả trước = **nhận trước**, không phải doanh thu; doanh thu **theo buổi làm xong**, đơn giá chốt lúc tạo | 17/12, 08/10 |
| T6 | Ví | **Làm ví** theo lý thuyết 3.3, 4.5 (sổ nội bộ, không phải ví điện tử) | 17/12 |
| T8 | Hoá đơn điện tử | Ngoài phạm vi; chỉ chừa chỗ nối | 17/12 |
| — | Doanh thu dịch vụ | Theo **dịch vụ đã làm xong**, giá sau giảm (R-20) | SKB, 17/12 |
| — | Thu hộ đối tác | **Không** là doanh thu phòng khám; sổ riêng giữ nguyên | 05/11 |
| — | Mọi thao tác nhân viên | Hoàn tác được, có lý do, có sự kiện (luật 01/10) | 01/10 |
| — | `tien_hoan_thuoc` | Là khoản phòng khám **nợ khách**, chưa phải tiền đã chi | 03/12 |
| M2 | Làm trước – thu sau mà có giảm giá | Ngày làm xong ghi **giá niêm yết**; giảm giá là dòng **giảm trừ ngày thu**, ngày cũ không đổi số. Khớp Thông tư 99/2025 (TK 521: giảm giá phát sinh sau → ghi giảm doanh thu kỳ phát sinh) | 21/12 |
| M14 | Ai xử lý ví để lâu và nợ quá hạn | **Quản lý** làm. Quản lý **tự đặt số ngày** thì nợ hiện trong danh sách cần nhắc. Quản lý được **hoàn tiền ví** và **xoá nợ** bất cứ lúc nào, không chờ đủ ngày. Lý do: vận hành còn sai nhiều, cần sửa tay được ngay. Chi tiết mục 4.6 | 21/12 |
| M9 | Gom lên prod | **Lên một lần cả khối** (mọi chặng qua staging cùng một đợt, deploy prod một lần). Đánh đổi đã biết: lỗi thì gỡ nhiều thứ cùng lúc. Tài liệu anh Quang không nói cách đưa lên, chỉ nói thứ tự giai đoạn (nguyên lý ch.11) | 21/12 |

## 2. Câu còn mở — đang theo MẶC ĐỊNH (Tuyền đổi được, không chặn code chặng 0–2)

| # | Câu | Mặc định đang theo | Chặn chặng |
|---|---|---|---|
| M1 (T3) | Phí khám ghi doanh thu lúc nào | Phiên khám **đầu tiên** của lượt hoàn tất (`consultation.completed`); không còn phiên hoàn tất nào (`consultation.reopened`) → đảo. Phiên khép bằng bàn giao không tính | 2 |
| M2 (Q13, AC02) | Làm trước – thu sau: giảm giá ghi ngày nào | Ngày làm xong ghi **giá niêm yết**; giảm giá là dòng giảm trừ **ngày thu**. **GIẢ ĐỊNH** — Tuyền chốt 21/12, chưa hỏi được PM và chị Hoài. Lý do không sửa ngày cũ: báo cáo ngày cũ đã chốt ca, đã gửi thì không được đổi số | 2 |
| M3 | Vật tư bán ở quầy ghi doanh thu lúc nào | Như thuốc: **lúc thu** (hàng giao ngay) | 2 |
| M4 | Sổ mới tính từ đâu | Từ ngày bật; mỗi khách một dòng **số dư đầu kỳ** (như sổ nợ đã làm). Ngày trước mốc: báo cáo ghi rõ "cách tính cũ" | 2, 3 |
| M5 (T5) | Giảm giá có điều kiện bị thu hồi khi huỷ một dịch vụ | **Không thu hồi** (giữ như hôm nay) | — |
| M6 (K2, A1) | Đã thu phí khám mặc định rồi BS tick dịch vụ khám | **Tick thay**: phần đã thu cấn sang dịch vụ khám mới, khách chỉ trả chênh | 3 |
| M7 (Q3) | Hoàn tác lần thu được tới khi nào | **Trong ngày thu và ca chưa chốt** — Tuyền chốt 22/12, thêm "trong ngày" 23/12; quá hạn thì Hoàn tiền hoặc "Khách không làm" | 5 |
| M8 | Trả bằng ví ở quầy | Một **hình thức thu mới `VI`** của lần thu (không phải tiền thật, dòng tiền bỏ qua) | 3 |

---

## 3. Hiện trạng theo lớp — chỗ gãy thật (tóm từ ba bản đồ)

### 3.1 Bảng

- Sự thật tiền: `payment_cycle` (một lần thu một dòng, trạng thái do trigger ép, cấm xoá —
  bản trigger cuối `20261031120000_tai_khoan_nhan.sql:114-162`) + `payment_bill_line` (ảnh chụp
  dòng lúc thu, chỉ thêm, `20260919000001:85`) + `payment_refund(_line)` (luỹ kế hoàn ≤ đã thu,
  `20261013100000:166-222`). **Nền này tốt, giữ.**
- `payment` là hình chiếu bị UPSERT đè (`payment_service.py:2169-2192`) — vẫn còn hai chỗ đọc
  (`cashier_board_service.py:435-444`, `xem_luot_service.py:724-753`).
- Không có bảng hoá đơn lưu sẵn: hoá đơn là hàm tính lại (`bill_service.py:1244`). Chỉ định
  (`service_order`) **không có cột tiền**.
- Ghi đè còn sống: `payment_cycle.tai_khoan_nhan_id` (`tai_khoan_nhan_service.py:441`,
  `doi_hinh_thuc_service.py:357`), `cong_no.so_tien` khi ghi lần hai (`cong_no_service.py:445`),
  thuế suất (`thue_suat_service.py:150-155`), `luot_vat_tu.don_gia` (`vat_tu_service.py:442`).
- Bảng tiền không trigger chặn: `tien_thua_giu_lai`, `vat_tu_ban`, `hoa_don_cong_ty` (còn
  ON DELETE CASCADE từ `payment_cycle`, `20261014156000:67`).
- Thiếu khoá ngoại: `payment_bill_line.visit_id`, `.source_id` (text đa hình),
  `tien_hoan_thuoc.payment_bill_line_id`, `vat_tu_ban.payment_cycle_id`.

### 3.2 Đường ghi

- Thu dịch vụ và thu thuốc chung một cửa `POST /payments` nhưng hai cơ chế chống bấm trùng và
  hai khối INSERT gần giống nhau (`payment_service.py:624` và `:957`).
- Giảm giá chỉ có lúc thu, cấp phiếu, chia xuống dòng (`bill_service.py:1292,1329`); công thức
  xem trước chép ở `thu-ngan/GiamGia.tsx:68`.
- Sự việc tiền **không phát sự kiện** nên không bên nào nghe được: phiếu hoàn chờ (chỉ
  `event_log`), giữ lại tiền thừa (không gì cả), khách trả thuốc (chỉ `event_log`).
- `tien_hoan_thuoc` không vào báo cáo, sổ nợ, chốt ca nào — tiền trả khách theo đường phiếu kho
  không trừ vào ca nào (khớp ghi chú nghi thiếu 740k ngày 08/12).
- Hoàn tác "làm xong" đưa `completed_at` về trống (`hoan_tac_service.py:1068-1070`) → không
  dùng cột này làm mốc doanh thu được; phải dùng sự kiện.

### 3.3 Đường đọc

| Câu hỏi | Số hàm đang trả lời | Lệch chính |
|---|---|---|
| Hôm nay thu bao nhiêu | 5–6 | Huỷ tính ngày huỷ hay ngày thu; hoàn theo `completed_at` hay `created_at` |
| Đã hoàn | 4 | Như trên |
| Khách còn nợ | 3 | CK chờ có tính không; `so_no` hay `cong_no` |
| Phòng khám nợ khách / tiền thừa | 4 | "Giữ lại" có trừ không |
| TM / CK | 4 | Đều đọc hình thức **mới nhất** → đổi hôm sau làm đổi số ngày cũ |
| Doanh thu thuần | 2 công thức trong **cùng một response** | `tom_tat_tai_chinh_service.py:95` khác `:112` |
| Theo bác sĩ / loại khám | 0 | Không có |

Lỗi tính cụ thể đã thấy: lịch sử quầy trừ hai lần phiếu đã hoàn một phần rồi huỷ
(`quay_thu_service.py:619-620` + `:642-643`); khối "Việc tiền còn chờ" cộng CK chờ hai lần
(`bao_cao_viec_tien_service.py:146-152`); cờ `tai_chinh_day_du` chỉ ép ở XLSX, JSON vẫn trả
(`reports.py:187-192` vs `:341`).

---

## 4. Đích ở tầng code

### 4.1 Module mới `src/clinicai/services/tai_chinh/` (mỗi tệp ≤ 400 dòng, hàm ≤ 60)

| Tệp | Việc | Loại |
|---|---|---|
| `gia_tri.py` | Giá trị ghi nhận của **một nguồn** (chỉ định, phí khám, thuốc, vật tư, buổi liệu trình) tại thời điểm hiện tại | hàm thuần + SQL |
| `nghia_vu.py` | Bốn số dư của **một khách**: ví, nhận trước, chờ hoàn, khách nợ — tính từ sự việc | hàm |
| `so_doanh_thu.py` | Ghi chênh lệch giá trị nguồn vào sổ (một chỗ ghi) | ghi |
| `so_nghia_vu.py` | Ghi chênh lệch bốn số dư vào sổ (một chỗ ghi) | ghi |
| `doc/dong_tien.py` | Thu, huỷ, hoàn, thực thu, TM/CK, theo tài khoản, quầy, người — **theo ngày xảy ra của từng việc** | đọc |
| `doc/doanh_thu.py` | Doanh thu gộp, giảm trừ, thuần; theo dịch vụ, loại khám, nhóm | đọc |
| `doc/nghia_vu.py` | Đầu kỳ, phát sinh, cuối kỳ của bốn số dư | đọc |
| `doc/can.py` | Phương trình cân cho một khoảng ngày, một khách, một cơ sở | đọc |
| `events/consumers/so_doanh_thu.py`, `so_nghia_vu.py` | Nghe sự kiện, gọi hai chỗ ghi trên | consumer |

Khuôn ghi **dùng lại đúng kiểu sổ nợ đang chạy** (`so_no_service.ghi_chenh_lech`,
`consumers/so_no.py`): đọc giá trị HIỆN TẠI bằng hàm, so với dòng cuối trong sổ, khác thì thêm
một dòng chênh; Postgres ép số dư sau = trước + chênh; một sự kiện ghi một lần. Sự kiện tới trễ,
tới hai lần vẫn ra một kết quả; ngày cũ không bao giờ bị sửa.

### 4.2 Bảng mới (migration — phác, người code chỉnh tên cột được, không đổi ý)

**`so_doanh_thu`** — mỗi dòng là một lần giá trị ghi nhận của một nguồn thay đổi.

| Cột | Kiểu | Việc |
|---|---|---|
| `clinic_id`, `clinic_patient_id`, `visit_id` | uuid, có khoá ngoại | khách, lượt |
| `service_order_id` / `payment_bill_line_id` / `lieu_trinh_buoi_id` | uuid null, khoá ngoại, CHECK đúng một cột có giá trị | nguồn |
| `nhom` | text CHECK (KHAM, DICH_VU, THUOC, VAT_TU, LIEU_TRINH) | để báo cáo theo nhóm |
| `loai` | text CHECK (GHI_NHAN, DAO, GIAM_TRU, DIEU_CHINH) | vì sao đổi |
| `gia_goc`, `giam`, `so_tien` | numeric(12,0); `so_tien` có dấu | phần chênh |
| `so_du_nguon` | numeric(12,0) ≥ 0 | giá trị hiện tại của nguồn sau dòng này (trigger ép = trước + `so_tien`) |
| `luc` | timestamptz | giờ sự việc (giờ của sự kiện), dùng để chia ngày |
| `su_kien_id`, `su_kien_ten`, `boi` | | truy về sự kiện gốc; UNIQUE (su_kien_id, nguồn) |
| `ghi_luc` | timestamptz default now() | giờ ghi |

Chỉ thêm (trigger cấm UPDATE/DELETE/TRUNCATE). Index (clinic_id, luc).

**`so_nghia_vu`** — mỗi dòng là một lần số dư của một khách thay đổi.

Cột: `clinic_id`, `clinic_patient_id`, `visit_id` (lượt gây ra, có thể null), `loai` (THU, HUY_PHIEU,
HOAN, BO_DICH_VU, LAM_XONG, TRA_THUOC, DUNG_VI, HOAN_VI, XOA_NO, KHOI_PHUC_NO, DAU_KY, DOI_CHIEU), bốn cặp
`chenh_*`/`so_du_*` cho `vi`, `nhan_truoc`, `cho_hoan`, `khach_no` (trigger ép từng cặp, `so_du_vi`
và `so_du_cho_hoan` ≥ 0), `luc`, `su_kien_id`, `ghi_luc`. Chỉ thêm. Index (clinic_id,
clinic_patient_id, luc).

**Cột / bảng nhỏ (Loại 2, 3 — phải ghi thật):**

| Thêm | Vì sao | Ghi lúc |
|---|---|---|
| `payment_cycle.quay_thu_id` + `quay_nguon` (THU_NGAN_CHON, THEO_LICH_TRUC); `payment_refund.quay_chi_id` + nguồn | Quầy đang đoán lại mỗi lần xem (`cashier_scope_service.py:23-26`) | lúc tạo phiếu |
| `gio_ca_hieu_luc` (giờ ca theo ngày bắt đầu) | Đổi giờ ca làm đổi ca của phiếu cũ | khi quản lý lưu giờ ca |
| `payment_cycle_doi_hinh_thuc.tai_khoan_cu/moi`; bỏ nhánh trigger cho UPDATE `tai_khoan_nhan_id` | Đổi tài khoản đang ghi đè | khi đổi |
| `payment_cycle.method` thêm `VI` (M8) | Trả bằng số dư ví | khi thu bằng ví |

### 4.3 Sự kiện

| Sự kiện | Mới / có | Ai nghe thêm |
|---|---|---|
| `service.completed`, `service.completion_undone`, `service.not_performed`, `service_order.cancelled/restored/carried_over` | có | so_doanh_thu, so_nghia_vu |
| `payment.service_collected`, `payment.medicine_collected`, `payment.collection_undone`, `payment.refunded` | có | so_doanh_thu, so_nghia_vu |
| `consultation.completed`, `consultation.reopened` (M1) | có | so_doanh_thu |
| `visit.exam_service_changed`, `visit.supply_changed` | có | so_nghia_vu |
| `payment.refund_requested` (phiếu hoàn chờ được lập) | **mới** | so_nghia_vu (chờ hoàn), so_no |
| `medicine.returned_by_customer` (khách trả thuốc, thay `event_log` `pharmacy.khach_tra_thuoc`) | **mới** | so_doanh_thu (giảm trừ), so_nghia_vu (ví) |
| `lieu_trinh.prepay_set` | có, đang **không ai nghe** | so_nghia_vu (nhận trước) |

Bên phát không sửa (luật backend: thêm bên nghe ở catalogue là đủ), trừ hai sự kiện mới.

### 4.4 Luật giá trị ghi nhận (`gia_tri.py`) — trái tim của doanh thu

| Nguồn | Có giá trị khi | Bằng |
|---|---|---|
| Chỉ định (gồm phụ thu kèm) | Đã làm xong và chưa bị hoàn tác | Đã thu: Σ `line_total` các dòng còn hiệu lực − phần đã hoàn. Chưa thu: giá niêm yết của dòng trong hoá đơn tính lại |
| Phí khám (M1) | Lượt có phiên khám hoàn tất | Như trên, theo dòng `exam` |
| Thuốc, vật tư (T1, M3) | Đã thu | Σ `line_total` − hoàn − khách trả thuốc (`tien_hoan_thuoc`) |
| Buổi liệu trình (T2) | Buổi làm xong | Đơn giá chốt của liệu trình |
| Dòng `EXTERNAL_PARTNER` | Không bao giờ | 0 |

Hệ quả (đều tự ra từ khuôn "ghi chênh lệch"): giảm giá lúc thu cho dịch vụ đã làm → dòng
GIAM_TRU ngày thu; hoàn tác lần thu của dịch vụ đã làm → giá trị quay về niêm yết (khách nợ
tăng); hoàn tác làm xong → dòng DAO ngày hoàn tác, ngày cũ giữ nguyên.

### 4.5 Luật bốn số dư (`nghia_vu.py`)

| Số dư | Bằng (tính từ sự việc) |
|---|---|
| Ví khả dụng | Tiền của dòng đã thu mà **dịch vụ bị bỏ / không làm / thuốc trả lại** (hàm `dong_tien_thua` đang có, mở ra mọi lượt của khách) − đã chuyển chờ hoàn − đã chi hoàn từ khoản ấy − đã dùng bằng hình thức `VI` |
| Nhận trước | Tiền đã cấn vào dòng mà dịch vụ **chưa làm** (gồm trả trước liệu trình còn buổi) |
| Chờ hoàn | Phiếu hoàn PENDING |
| Khách nợ | Giá trị đã ghi nhận − phần đã cấn trừ vào nó |

"Giữ lại tiền thừa" không còn là một bảng: tiền **nằm sẵn trong ví**. Chiều PHAI_TRA của sổ nợ
= ví + nhận trước + chờ hoàn của lượt đã về → đường cũ phải chết (mục 5).

### 4.6 Quản lý xử lý ví và nợ (M14, Tuyền chốt 21/12)

| Việc | Ai | Khi nào | Ghi gì |
|---|---|---|---|
| Đặt số ngày nhắc nợ | Quản lý | Lúc nào cũng đổi được | Một cài đặt theo phòng khám, ví dụ mặc định 30 ngày. Ghi ai đổi, lúc nào, số cũ, số mới |
| Danh sách "nợ cần nhắc" | Quản lý xem | Mỗi lần mở | Khách có nợ cũ hơn số ngày đã đặt, chia nhóm theo tuổi nợ (0–7, 8–30, 31–60, trên 60). **Tính ra từ sổ**, không lưu cờ "quá hạn" |
| Hoàn tiền ví | Quản lý | Bất cứ lúc nào | Chuyển ví → chờ hoàn (loại `HOAN_VI`), rồi chi như phiếu hoàn đang có. Bắt lý do |
| Xoá nợ | Quản lý | Bất cứ lúc nào | Dòng `XOA_NO` trong `so_nghia_vu`: khách nợ giảm, **doanh thu không đổi**. Bắt lý do. Có lệnh bù "khôi phục nợ" (luật 01/10: hoàn tác được) |

- "Nhắc" ở đây nghĩa là **hiện trong danh sách cho quản lý gọi tay**. Máy **không** tự gửi Zalo hay SMS:
  đó là gửi dữ liệu khách ra ngoài, phải hỏi riêng.
- Phương trình cân thêm một số hạng. Nợ bị xoá làm khách nợ giảm mà không có tiền vào:
  `Thực thu ròng = Doanh thu thuần − Nợ đã xoá + Δ(ví + nhận trước + chờ hoàn) − Δ(khách nợ)`.
  Báo cáo tháng hiện "Nợ đã xoá" thành dòng riêng. Đây là chi phí nợ không thu được, không phải
  giảm doanh thu. Cách hạch toán cần chị Hoài xác nhận.
- Hai sự kiện mới: `debt.written_off`, `debt.write_off_undone`. Thêm `wallet.refund_requested`,
  hoặc dùng lại `payment.refund_requested` có nguồn là ví. Người code chọn, ghi lý do trong PR.
- Quyền: chỉ vai quản lý. Cắt quyền **ở máy chủ**, trả cờ `co_the_xoa_no` cho màn.

### 4.7 Lớp đọc và cửa API

- Một cửa mới chỉ đọc `GET /api/v1/tai-chinh/tong-hop?tu&den&co_so&ca` trả ba khối + khối
  `can` (lệch = 0 hay không, lệch ở khách nào). `response_model` Pydantic, cắt khối theo quyền
  **ở máy chủ**.
- Các cửa đang có giữ đường dẫn, đổi ruột sang lớp đọc mới: `/reports/cuoi-ngay`, `/hoa-don`,
  `/cashier/lich-su`, `/hoa-don/xuat…`, chốt ca. Màn không đổi bố cục ở chặng 1–2.

---

## 5. Đường cũ phải chết (luật 2) — mỗi dòng có test đếm "chỉ được giảm"

| Đường cũ | Xử lý | Chặng |
|---|---|---|
| 5 hàm "thu trong ngày" (`gom_bao_cao`, `tong_lich_su`/`gom_theo_khach`, tổng tự cộng ở `GiaoDich.tsx:152`, `_period`, `tom_tat_tai_chinh`) | gọi `doc/dong_tien` (`su_viec_tien`, 1a) | 1 |
| ~~`dung_hoa_don` (xuất hoá đơn MISA) → `doc/doanh_thu`~~ | **GIỮ theo ngày thu** (Tuyền chốt 22/12): hoá đơn MISA xuất theo phiếu thu như cũ, không chuyển sang sổ doanh thu — số trên tệp thuế không đổi. Không phải đường cũ cần giết | — |
| Đọc bảng `payment` (`cashier_board_service.py:435`, `xem_luot_service.py:724`) | đọc `payment_cycle`; sau đó ngừng ghi `payment` | 1, 6 |
| Hai "doanh thu thuần" (`tom_tat_tai_chinh_service.py:95,112`) + "doanh thu thuần" theo hàng hoá (`bao_cao_cuoi_ngay_service.py:458,470`, màn `BangHangHoa.tsx` — sót ở bản đồ, tìm ra 21/12) | `doc/doanh_thu`; xoá cả ba | 4 (dời từ 2: đổi số trên màn = cổng 3) |
| 4 hàm "phòng khám nợ khách" + `tien_thua_giu_lai` + `so_no` chiều PHAI_TRA | `nghia_vu()`; bảng giữ lại thành chỉ đọc lịch sử | 3 (3d: giữ lại xoá, quầy + việc tồn đọc ví — test `test_duong_giu_lai_da_xoa.py`); báo cáo + ngừng ghi PHAI_TRA ở 4 |
| 3 hàm "khách còn nợ" | `nghia_vu().khach_no` | 4 |
| `event_log` làm sự thật tiền (`chot_0d.py:29`, hoàn chờ, khách trả thuốc) | sự kiện bus | 3 |
| Công thức giảm giá ở `GiamGia.tsx:68` | máy chủ trả số xem trước | 1 |
| `ket_tien_mat_ca`, nhãn `audit_labels.py:413,502` | xoá (đã tắt từ 03/12) | 6 |

---

## 6. Thứ tự làm — một kế hoạch, sáu chặng theo phụ thuộc

**Đổi cách làm (Tuyền 21/12 tối):**
- Từ 1b-D trở đi, viết hết code các chặng còn lại trên một nhánh, mỗi chặng một commit.
- Trong lúc làm chỉ chạy test liên quan; vẫn viết test trước và thử ngược cho logic tiền.
- CI máy, soát thiết kế và mở PR chỉ làm **một lần ở cuối**.
- Đổi màn nhân viên (chặng 3–5) vẫn viết luôn. Tuyền xem trên staging trước khi merge.
- Bỏ luật "mỗi chặng một PR ≤ 400 dòng" cho khối này.

Cả khối đi theo một bảng kiểm này và nghiệm thu chung bằng phương trình cân.

**Việc mang sang từ soát 1b-C:**
- "Sổ của tôi" lệch giờ tạo phiếu và giờ tiền về. Áp cho cả ô `thuc_thu` của tab Giao dịch. Chốt ở 1c.
- Thêm một dòng comment ở `thuc_thu_giao_dich`: không lọc cơ sở ở bước đọc dòng tiền, vì danh sách phiếu đã lọc cơ sở.
- Bài test 1b-B: thêm một khẳng định chặt TM + CK = Tổng thu, chỉ cho phiếu do chính bài test tạo.
- Thêm ca test cho `scope_actor`, CK chờ, và phiếu bị lọc khỏi tab.

| Chặng | Làm | Migration | Đổi màn (cổng 3) | Xong khi |
|---|---|---|---|---|
| **0 Nền** | Module rỗng + 9 kịch bản mục 7 viết thành test (đỏ có chủ đích ở chỗ chưa làm); đếm prod chỉ đọc: dịch vụ làm xong chưa thu, khách có tiền thừa, `tien_hoan_thuoc` chưa chi | không | không | test chạy, số đo có |
| **1 Dòng tiền một luật** | `doc/dong_tien` theo ngày xảy ra của từng việc (huỷ theo `closed_at`, hoàn theo `completed_at`, đổi hình thức tính ngày đổi); quầy/ca đóng dấu; `gio_ca_hieu_luc`; tài khoản vào sổ đổi; sửa 3 lỗi tính ở mục 3.3; cắt quyền ở máy chủ | có (cột, bảng nhỏ) | không (số có thể đổi ở chỗ đang sai — kèm bảng đối chiếu cũ/mới) | 6 hàm còn 1; mở lại ngày cũ không đổi số |
| **2 Sổ doanh thu** | `so_doanh_thu` + `gia_tri.py` + consumer + `doc/doanh_thu`; chạy **song song** với số cũ 7 ngày trên staging/prod, hiện ở cửa mới | có | không | test KB1–KB9 phần doanh thu xanh; chênh với số cũ giải thích được từng dòng |
| **3 Ví và nghĩa vụ** | `so_nghia_vu` + `nghia_vu.py` + consumer; hai sự kiện mới; hình thức `VI`; "giữ lại" = vào ví; quản lý hoàn ví, xoá nợ, khôi phục nợ (4.6) | có | **có**: hộp check-out ("Giữ trong ví"), quầy hiện số dư ví, nút trả bằng ví | phương trình cân = 0 trên dữ liệu thử; PHAI_TRA chết |
| **4 Một báo cáo** | Báo cáo cuối ngày, hoá đơn, chốt ca đọc ba khối mới; khối "Khách nợ cuối ngày" (H6); danh sách "nợ cần nhắc" theo số ngày quản lý đặt, chia tuổi nợ (4.6); canh gác phương trình cân mỗi đêm vào kho lỗi | không | **có**: nhãn và số "Doanh thu thuần" đổi nghĩa | chủ phòng khám đọc được KB chị A trên màn |
| **5 Quầy sửa được việc đi cùng tiền** | Q1 "Khách không làm dịch vụ này" một lệnh (việc + tiền); M7 hạn hoàn tác; Q4 dịch vụ đã về còn chờ | không | **có** | 331/1.077 loại lượt "về rồi còn chờ" có lối xử lý |
| **6 Dọn** | Ngừng ghi `payment`; khoá ngoại thiếu; `don_khach_thu` khai đủ bảng tiền mới; bỏ `ket_tien_mat_ca` | có | không | test đếm về 0 |

Chặng 0–2 không đổi màn nhân viên → làm ngay khi duyệt. Chặng 3–5 cần Tuyền xem bản mẫu màn
trước (cổng 3).

**Chặng 1 chia PR (21/12, bản đồ của agent `tim-cho-sua`):**
- **1a** `su_viec_tien`: một hàm, chưa ai gọi.
- **1b-A** module thuần `tai_chinh/doc/tong_dong_tien.py`: gom thành tổng, hình thức, tài khoản, ngày, loại, người.
- **1b-B** lịch sử quầy:
  - `tong_lich_su` gọi sang `tong_dong_tien`;
  - sửa lỗi trừ hai lần ở `quay_thu_service.py:619-620` và `:642-643`.
- **1b-C** ô "Đã thu hôm nay" của `GiaoDich.tsx:152` lấy tổng do máy chủ trả. **Cổng 3:** số nhỏ đi vì trừ huỷ và hoàn, phải chờ Tuyền đồng ý.
- **1b-D** `_period` và `tach_tai_khoan` (danh sách hoá đơn) gọi sang module mới.
- **1b-E** `gom_bao_cao` thay phần cộng tiền, giữ truy vấn phụ lấy tên và danh sách; `tom_tat_tai_chinh` đổi theo. Chạy song song số cũ/mới trên staging.
- **1c** migration:
  - quầy và ca ghi lúc tạo phiếu;
  - sổ đổi tài khoản;
  - cờ `tai_chinh_day_du` cắt ở máy chủ.

Tệp đã vượt trần (`bao_cao_cuoi_ngay_service.py`, `quay_thu_service.py`, `hoa_don_projection.py`) chỉ được thêm
dòng gọi sang module mới. Mỗi PR có bảng số cũ/mới.

**Chặng 2 đã làm (21/12) — khác bản phác ở 4.2:**
- Khoá nguồn là cặp chữ (`nguon_loai`, `nguon_id`) như `payment_bill_line`, không phải ba cột uuid,
  vì phí khám có nguồn `exam-{lượt}` / `exam-{lượt}-selected-{giá}` không phải uuid.
- Bỏ cột `gia_goc` và `giam`: tính được từ dòng GHI_NHAN và GIAM_TRU cùng nguồn.
- Mốc bật sổ `tai_chinh_moc` (chung hai sổ): lượt tạo trước mốc thì lần ghi đầu là `DAU_KY`, không vào doanh thu
  kỳ — chỉ khi đầu kỳ **chưa nạp xong**; nạp xong rồi thì việc làm mới của lượt cũ là doanh thu thật (sửa 23/12). Giới hạn đã biết: lượt cũ làm xong trước mốc mà bị hoàn tác sau mốc thì dòng đảo vẫn là DAO thật.
- Chưa hiện số sổ trên báo cáo. `bao_cao_cuoi_ngay_service.py` đã quá trần, và hiện cạnh số cũ cũng là
  đổi màn, nên chặng 4 thay hẳn. Chặng 2 có `doanh_thu_ky` + `doanh_thu_thuan`, đối chiếu bằng KB.
- Chưa có việc đối soát định kỳ sổ ↔ `gia_tri` (sổ nợ có). Làm cùng canh gác phương trình cân ở chặng 4.
- Khách trả thuốc giờ phát `medicine.returned_by_customer` / `medicine.customer_return_undone` trên
  bus. Dòng `event_log` cũ giữ tới chặng 3 (mục 5, `event_log` làm sự thật tiền).
- KB9 làm buổi bằng SQL rồi phát `service.completed`, vì lệnh thật không chạy khi chỉ định chưa
  xếp phòng trong khuôn liệu trình. M1 (phí khám) nằm ở `test_so_doanh_thu_db.py`.

**Chặng 3a đã làm (21/12) — sổ nghĩa vụ, khác bản phác ở 4.2 / 4.5:**
- Sổ `so_nghia_vu` ghi số dư theo **phần** của khách, không theo khách:
  - `luot:<id>`: mọi nguồn tiền của một lượt;
  - `lieu_trinh:<id>`: tiền trả trước của gói, gồm cả tiền buổi lẻ đã thu rồi huỷ mà gói giữ;
  - `vi`: ví chung (dùng ví, hoàn ví — 3c).

  Số dư của khách bằng tổng dòng cuối của từng phần. Chia phần để mỗi sự kiện chỉ tính lại hoá đơn
  của lượt bị chạm; tính lại mọi lượt của khách mỗi lần thì quá nặng.
- Luật một nguồn (`tai_chinh/nghia_vu.py`). Tiền đang giữ = đã thu − đã hoàn (kể cả hoàn đang chờ), so với
  giá trị ghi nhận:
  - đã ghi nhận: thừa vào ví, thiếu thành khách nợ;
  - chưa ghi nhận và việc đã bỏ: vào ví;
  - chưa ghi nhận và việc còn làm được: nhận trước;
  - phiếu hoàn đang chờ: chờ hoàn.

  Gói: tiền trả trước − buổi đã làm bằng tiền ấy. Gói đang làm thì là nhận trước, dừng/xong thì vào ví.
- Phiếu hoàn có hai sự kiện bus mới: `payment.refund_requested` (lập phiếu chờ) và `payment.refund_closed`
  (đóng, không chi). Phát ở `tai_chinh/ghi/su_kien_hoan.py`. Dòng `event_log` cũ vẫn giữ.
  - Khung KB không bắt được thiếu sự kiện, vì bên nhận chạy một lần lúc đọc và tính số hiện tại.
    `test_so_nghia_vu_db.py` chạy bên nhận sau từng bước.
- Giới hạn đã biết: phí khám đã thu mà phiên khám không bao giờ hoàn tất (khách về sớm) nằm mãi ở nhận
  trước. Chặng 3b/4 quyết: chuyển sang ví lúc lượt đóng, hay để quản lý xử lý.

**Chặng 3b đã làm (21/12) — quản lý xử lý nợ (M14):**
- Khối + quyền mới `xu_ly_no_vi` / `accounting.debt.manage`, mặc định chỉ Quản lý
  (`permissions/quyen_tai_chinh.py`; migration `20261221150000_xu_ly_no.sql` thêm vào gói mẫu
  MANAGEMENT và cấp cho quản lý hiện có — đổi quyền bằng migration).
- Xoá nợ theo **lượt**: bảng sự việc `xoa_no` (ai, lúc nào, bao nhiêu, lý do); khôi phục = đóng dòng
  (`khoi_phuc_luc/boi`, `ly_do_khoi_phuc`), không xoá. Một lượt một lần xoá còn hiệu lực (chỉ mục duy
  nhất một phần — hai người bấm cùng lúc thì một người thắng, người kia 409). Sự kiện
  `debt.written_off` / `debt.write_off_undone`.
- Sổ nghĩa vụ thêm cột `no_da_xoa` (chênh + số dư). Luật `ap_xoa_no`: xoá chỉ có hiệu lực tới số nợ
  đang có — nợ nhỏ đi sau đó (khách trả, hoàn tác làm xong) thì phần xoá thừa về 0, **không** thành ví.
  Phương trình cân có số hạng "− Δnợ đã xoá" (khung KB `Ngay.xoa`); KB10 chạy qua ba lớp.
- Nợ của **liệu trình** (làm vượt trả trước) chưa xoá được ở đây — sửa ở liệu trình.
- Số ngày nhắc nợ: bảng chỉ-thêm `nhac_no_cai_dat` (1–365, mặc định 30). Tuổi nợ, nhóm tuổi,
  "cần nhắc" tính ra lúc đọc, không lưu.
- Màn mới `/no-va-vi` (chỉ Quản lý, không chạm màn nhân viên đang dùng). Ví thêm ở 3c.

**Chặng 3c đã làm (21/12) — trả bằng ví, hoàn ví (M8, M14):**
- Hình thức thu mới `VI` (migration `20261221160000_tra_bang_vi.sql`):
  - lần thu VI không có phần TM/CK, PAID ngay, không xuất hoá đơn POS;
  - không vào két / dòng tiền (`dong_tien.su_viec_cua_lan_thu` bỏ qua), vì tiền đã vào két ở lần thu gốc;
  - không đổi hình thức được, cả hai chiều — Postgres ép bằng CHECK + trigger, lỗi trả 409.
- Ví **tính từ sự thật trong giao dịch**, không đọc sổ (sổ ghi sau commit nên có thể trễ):
  - `tai_chinh/vi.py`: `vi_kha_dung` = Σ phần ví của khách, gồm phần `vi` = −Σ lần thu VI còn PAID;
  - `chan_vi_am` khoá theo khách (`khoa_khach`, advisory xact lock — cùng khoá bên nhận sổ nghĩa vụ dùng)
    rồi tính ví; âm thì 409.
  - Hai đường tiêu ví cùng qua đây: thu bằng ví (cả hai nhánh của `record_payment`) và lập phiếu hoàn
    (`phat_hoan` bước chờ / chi ngay). Test tranh chấp: hai lệnh cùng đợi khoá, chỉ một lệnh qua.
- Tiền thừa **vẫn nằm ở phần lượt/gói nơi nó sinh ra**; ví của khách là tổng mọi phần. Dùng ví trả lượt
  sau sinh dòng loại `DUNG_VI` ở phần `vi` (không thêm sự kiện mới — bỏ `wallet.used`,
  `wallet.refund_requested` của bản phác).
- **Hoàn ví = phiếu hoàn tiền thừa sẵn có của lượt** (`HoanTienService.hoan_tien_thua`), gọi qua
  `xu_ly_no.hoan_vi` (quyền `accounting.debt.manage`), `POST /api/v1/tai-chinh/hoan-vi`. Hoàn theo hình
  thức lần thu gốc (lần thu gốc là VI thì hoàn tiền mặt). Phần của liệu trình hoàn ở màn liệu trình.
- Màn: quầy (`ChiaHinhThuc`) có chip "Ví (còn X)"; `/no-va-vi` có mục "Ví khách" + [Hoàn ví]
  (cờ `co_the_hoan` / `ly_do_khong` do máy chủ tính).
- Gộp bảng tên hình thức (4 bản chép tay) về `phan_thu.TEN_HINH_THUC` (luật 1).
- Giới hạn đã biết:
  - **KB1 "hoàn 400k từ ví" chưa làm đúng chữ**: hoàn ví hoàn trọn tiền thừa của lượt, chưa hoàn một
    phần. Cần thì thêm ô số tiền ở chặng sau.
  - Khôi phục một dịch vụ đã bỏ sau khi tiền thừa của nó đã dùng trả lượt khác có thể làm ví âm
    (đường khôi phục chưa gọi `chan_vi_am`). Chặng 4 có bộ canh số dư đêm bắt ví âm.

**Chặng 3d đã làm (21/12) — bỏ "giữ lại", việc tồn đọc ví:**
- Tuyền chốt hai câu:
  - check-out còn tiền thừa: **không chặn, tự vào ví**. Khối khi về chỉ báo "Tiền thừa X — đã vào ví
    khách" kèm [Hoàn cho khách];
  - việc tồn "phòng khám nợ khách": **chỉ ví khách > 0**. Dịch vụ đã thu chưa làm và thuốc đã thu chưa
    giao là nhận trước: không còn là việc tồn, quầy không kéo lượt cũ vì chúng.
- Đường cũ đã xoá:
  - `TienThuaService` (giữ lại / huỷ giữ lại), hai cửa `/reception/checkout/giu-lai-tien-thua` và
    `huy-giu-lai-tien-thua`, nhánh proxy và nút ở `KhoanNoKhiVe.tsx`;
  - cờ chặn tiền thừa ở `checkout_service`;
  - việc tồn CHUA_LAM (`_mo_ta_chua_lam`);
  - quầy và việc tồn đọc chiều PHAI_TRA của sổ nợ → đọc `VI_LUOT_MO_SQL` / `vi_luot_mo` (sổ nghĩa vụ).
- Bảng `tien_thua_giu_lai` chỉ còn lịch sử: Postgres cấm INSERT/UPDATE/DELETE/TRUNCATE (migration
  `20261221170000_giu_lai_chi_doc.sql`). Báo cáo cũ vẫn đọc được tới chặng 4.
- Test đếm `test_duong_giu_lai_da_xoa.py`: dấu "giữ lại" ở mốc 0; chiều PHAI_TRA ra ngoài `so_no_service.py`
  ở mốc 0.
- **Sửa lỗi tìm thấy khi làm:** CK đang chờ xác minh ở dịch vụ đã bỏ / gói đã dừng từng thành **ví**, nên khách
  trả "bằng ví" được bằng tiền chưa về. Nay ví chỉ tính tiền đã về (`DongNguon.cho_ck`, `Goi.cho_ck`).
  CK chờ vẫn coi là đã trả (không thành khách nợ), cùng luật quầy.
- Dọn dữ liệu thử khai thêm năm bảng mới (`quay_lap_phieu`, `payment_cycle_doi_tai_khoan`,
  `so_doanh_thu`, `so_nghia_vu`, `xoa_no`) — migration `20261221180000_don_khach_thu_tai_chinh.sql`.
  Thiếu thì "Dọn dữ liệu thử" hỏng với mọi khách thử đã thu tiền từ 1c-4.
- Lỗi có từ trước tìm ra khi chạy cả bộ test, đã sửa:
  - nhãn `xoa_no` thiếu trong `audit_labels`;
  - `LIMIT` cắt im ở danh sách xoá nợ (thêm `canh_bao_neu_day`);
  - SQL `SELECT true` ở `xu_ly_no`;
  - lego "Nợ và ví" đứng sau Đối tác (Đối tác phải cuối);
  - bộ tuple dư dấu phẩy ở consumer sổ nghĩa vụ.
- Giới hạn đã biết — làm ở chặng 4:
  - khách về rồi mới trả CK (chờ xác minh) thì **sổ nợ** cũ của lượt đứng yên, vì CK chờ không phát sự kiện
    (`payment_service`, `if not dien_tu`). Ghim bằng `test_so_no_ck_cho_sau_ve_db.py` (xfail strict);
  - báo cáo tiền thừa (`bao_cao_tien_thua`, `bao_cao_viec_tien`) và chiều PHAI_TRA của `so_no` vẫn ghi /
    đọc như cũ. Chặng 4 đổi báo cáo rồi ngừng ghi.

**Chặng 4 đã làm (22/12) — báo cáo đọc ba khối:**
- Tuyền chốt bốn câu (22/12):
  - "Khách còn nợ" chỉ tính **lượt đã về**;
  - CK chờ xác minh **không** là nợ;
  - "Doanh thu thuần" theo hàng hoá tính lại từ **sổ doanh thu**;
  - file xuất hoá đơn MISA **giữ theo ngày thu** (mục 5).
- Một luật "lượt đã về" cho mọi nơi đọc nợ: `nghia_vu.sql_luot_da_ve(v, moc)`.
  Đã ra về lúc mốc, hoặc lượt của ngày trước. Dùng ở:
  - `no_luot_da_ve`: quầy, việc tồn, "Khách còn nợ" của công nợ;
  - `no_luot_tai` / `khach_no_ky`: báo cáo xem ngày cũ ra đúng số của ngày ấy;
  - màn "Nợ và ví" (`no_va_vi`): lượt khách còn trong phòng khám không hiện nợ.
- Sổ nợ cũ (`so_no`) chỉ còn ghi chiều PHAI_THU:
  - chiều PHAI_TRA ngừng ghi; dòng PHAI_TRA cũ trên prod để nguyên, không ai đọc;
  - đã xoá `doc_so_du_mo`, `quay_cua_no`, `NHAN_LOAI` (test đếm `test_duong_giu_lai_da_xoa.py` cấm gọi lại);
  - luật "thuốc đã thu chưa giao là PHAI_TRA" không còn: docstring 3d viết sai, đã sửa.
- Tiền thừa và việc tồn đọc ví theo lượt (`vi_theo_luot`, `vi_luot_mo`) thay vì sổ nợ.
- CK chờ xác minh nay lên bus bằng sự kiện `payment.transfer_pending` (`tai_chinh/ghi/su_kien_ck_cho.py`).
  Lỗ "khách về rồi mới trả CK" của 3d đã vá; `test_so_no_ck_cho_sau_ve_db.py` hết xfail.
- Báo cáo cuối ngày:
  - hàng hoá tách ra `services/bao_cao_hang_hoa.py`;
  - cột "Doanh thu thuần" đọc sổ doanh thu, nên dịch vụ làm xong chưa thu vẫn có doanh thu;
  - thêm dòng **"Khách còn nợ cuối ngày"** (`khach_no_ky`, có số đầu ngày).
- Cửa mới `GET /api/v1/tai-chinh/tong-hop?tu&den` (`tai_chinh/doc/tong_hop.py`):
  - trả ba khối của kỳ (dòng tiền, doanh thu theo nhóm, nghĩa vụ đầu/cuối) và **phép cân theo khách**;
  - quyền `accounting.finance.full`. Không dùng `report.view`, vì lễ tân có quyền ấy;
  - tối đa 92 ngày; ngày rác thành hôm nay; tu > den trả 422;
  - chỉ cả phòng khám, không lọc cơ sở/ca: ví không thuộc cơ sở nào, và luật ca còn chờ Tuyền.
- Phép cân (mỗi khách, mỗi kỳ):
  - công thức: thực thu ròng = DT thuần − Δ nợ đã xoá + Δ (ví + nhận trước + chờ hoàn) − Δ khách nợ;
  - khung KB kiểm phép cân **từng ngày** của mọi kịch bản. Kiểm cả kỳ thì bỏ sót nhận trước / chờ hoàn
    (bằng 0 ở hai đầu); thử ngược đã cho thấy điều đó.
- Máy canh mỗi đêm (`services/canh_gac_tai_chinh.py`, gọi từ `canh_gac.mot_vong`):
  - cảnh báo `tai_chinh_khong_can`: phép cân của hôm qua lệch;
  - cảnh báo `vi_khach_am`: có ví khách âm;
  - tính một lần mỗi ngày; nội dung chỉ số đếm và số tiền;
  - lỗi không làm chết vòng canh gác.
- Còn lại cho chặng 6:
  - hai dòng "nợ" của khối dòng tiền vẫn đọc `doc_so_no_ky` (sổ nợ cũ);
  - 17 chỗ `coalesce(v.location_id, ah.location_id)` để nguyên.

**Chặng 5 đã làm (22/12) — quầy sửa được việc đi cùng tiền.** Tuyền chốt 22/12 (năm câu):
- **M7 — hoàn tác lần thu chỉ trong ca chưa chốt** (thay luật 01/10 "không hạn"):
  - `tai_chinh/ghi/han_hoan_tac.py` (`lan_thu_qua_ca`, `chan_qua_ca`) dùng `KHOA_TRUOC_SQL` của chốt ca;
  - `void_payment` chặn 409; quầy và Giao dịch hiện lý do; mở khoá ca **trong ngày** thì hoàn tác lại
    được. Từ 23/12, sang ngày khác thì không hoàn tác nữa, kể cả ca chưa chốt hay đã mở khoá;
  - CK chờ xác minh vẫn huỷ được sau chốt.
- **Q1 — "Khách không làm dịch vụ này" ở quầy thu** (`thu-ngan/KhachKhongLam.tsx`):
  - KHÔNG lệnh mới — gọi bỏ chỉ định có sẵn; tiền tự vào ví, buổi liệu trình giữ trong gói;
  - người có `payment.service.collect` bấm được cho dòng ĐÃ THU (`ghi/khach_khong_lam.py`);
  - hoàn tác đặt lại chỉ định; ví đã tiêu thì 409 (không để ví âm).
- **Q4 — "Dịch vụ đã về còn chờ"** ở tab Việc còn tồn (`hoa-don/DaVeConCho.tsx`):
  - một hàm đọc `doc/da_ve_con_cho.py`; bảng hoá đơn (`_chua_lam`) gọi lại nó — câu SQL cũ đã xoá;
  - ba nút: Đã làm (quên bấm) → màn phòng; Làm đợt sau → bảng sự việc `hen_lam_dot_sau`
    (migration `20261222100000`, có [Bỏ hẹn]); Khách không làm → như Q1;
  - sự kiện `service_order.deferred` / `service_order.deferral_undone` (không sổ nào nghe).
- Đường cũ: quyền bỏ chỉ định gọi thẳng `doi_quyen` → qua `doi_quyen_bo_chi_dinh`;
  `_CHUA_LAM` → gọi `dich_vu_da_ve_con_cho`; câu hướng dẫn "đánh dấu không làm ở phòng" → nút sang khu Q4.
- Chưa có: trigger notify cho `hen_lam_dot_sau` (màn tự tải lại sau khi bấm).

**Chặng 6 đã làm (22/12) — dọn.**
- **Ngừng ghi `payment`:**
  - `_ghi_da_thu` không còn INSERT, `void_payment` không còn UPDATE bảng ấy;
  - "đã thu chưa" ở mọi nơi = có lần `payment_cycle` PAID (quầy, check-out, xem lượt, tiến trình, ghi chú khách, nhà thuốc, chỉ định, báo cáo `khach-con-no.sql`);
  - chống thu trùng thuốc vẫn ép ở Postgres (`uq_payment_cycle_thuoc_mot_lan_song` + khoá lượt); dịch vụ vốn thu nhiều lần;
  - huỷ lần thu legacy chỉ khi nó là lần PAID mới nhất (đúng luật cũ "lần hình chiếu đang trỏ");
  - bỏ kiểm "khoản đã thu gắn sai bệnh nhân": lần thu gắn lượt;
  - POS outbox bỏ khoá `payment_id`; sự kiện `payment.*` trong `event_log` dùng `aggregate_id` = lần thu;
  - 8 màn nghe tin `payment_cycle` thay `payment`;
  - còn 3 chỗ ĐỌC `payment` (luật chặn "tiền dịch vụ cũ không truy được dòng", `finance_gate.py` và `bill_service.py`), đọc dữ liệu đã đóng băng, bỏ khi DROP bảng;
  - test đếm `test_duong_payment_da_tat.py`: ghi 0, nghe 0, đọc ≤ 3.
- **Khoá ngoại** (migration `20261222120000`):
  - `payment_bill_line` → `visit`, `tien_hoan_thuoc` → `payment_bill_line`, `vat_tu_ban` → `payment_cycle`;
  - thêm `NOT VALID`, VALIDATE khi không có dòng cũ mồ côi (có thì giữ NOT VALID, in NOTICE, không sửa dữ liệu).
- **`don_khach_thu`** khai thêm `hen_lam_dot_sau`, `vat_tu_ban`, `tien_hoan_thuoc` (`20261222110000`).
- **CHƯA làm, chờ Tuyền:**
  - DROP `ket_tien_mat_ca` (bảng còn dữ liệu thật — cổng 2; code đã thôi dùng từ 03/12);
  - dòng "nợ" của khối Dòng tiền vẫn đọc sổ nợ cũ `doc_so_no_ky`. Chuyển sang sổ nghĩa vụ thì số trên màn đổi (cổng 3), và phải chốt cách tách TM/CK của "nợ thu được";
  - DROP bảng `payment` + cột `payment_id` (sau khi prod chạy ổn một thời gian);
  - 17 chỗ `coalesce(v.location_id, ah.location_id)`.

### Đợt 22/12 — bù theo tài liệu nghiệp vụ AC01–AC13

- **Thu một phần (AC03), `tai_chinh/thu_mot_phan.py`.** Phiếu ghi đúng tiền khách đưa; doanh
  thu không bớt; phần thiếu nằm trên từng dòng (`con_no`), lần sau quầy hiện "(trả nốt)", trả
  bao nhiêu lần cũng được. Dịch vụ đã làm thì phần thiếu là "khách nợ". Một dòng thiếu chỉ được
  trả nốt một lần cùng lúc (ép ở Postgres).
- **Chia tiền trả thiếu xuống dòng** (`chia_con_no`): trả đủ vật tư và liệu trình trả trước (bắt
  buộc) → phần thiếu của lần trước → các dòng còn lại theo thứ tự hoá đơn, nên phần thiếu dồn về
  dòng cuối. Giảm giá chia theo tỉ lệ giá trước, rồi mới tính phần thiếu. Thuốc phải trả đủ.
- **Hoàn tác:** huỷ lần thu sau trước, lần thu trước sau. Phần thiếu đã được quản lý xoá nợ thì
  khôi phục nợ rồi mới huỷ phiếu — nếu không, thu lại bị trừ hai lần và doanh thu hụt.
- **Trả dư (AC04):** thu ngân bấm "Giữ … vào ví khách"; không bấm thì thối lại như cũ.
- **Hoàn một phần ví:** quản lý nhập số tiền; phần còn lại ở trong ví.
- **Bù nợ cùng lượt trước, còn dư mới vào ví (Tuyền chốt 22/12: "Sửa cả hai"),
  `tai_chinh/ghi/bu_no.py`.** Khách trả thiếu rồi bỏ một món: tiền thừa trả phần còn thiếu của
  CHÍNH lượt đó, bằng một lần thu hình thức Ví máy tự ghi (`bill_revision = bu-no-cung-luot`).
  Làm lại món đã bỏ thì máy tự huỷ lần bù. Khách đã trả nốt sau đó thì phải huỷ lần trả nốt trước.
  Không bù cho lượt khác, không bù nợ quản lý đã xoá.
- **Phiếu ngày cũ chỉ Quản lý hoàn, mọi cửa (Tuyền chốt 22/12: "Sửa cả hai").** Nút "Hoàn tiền
  thừa" ở quầy, ở check-out và hoàn ví cũng theo luật này (`tai_chinh/ghi/hoan_phieu_cu.py`);
  người khác thấy một câu thay cho nút.
- **Xem riêng bốn số và truy nguồn (AC07, AC08):** màn `/bao-cao-tai-chinh`, bấm vào số ra từng
  dòng: khách, giờ, loại dòng, sự kiện nguồn, lượt khám hoặc phiếu.
- **"Giá trị dịch vụ chốt mới"** = Σ giá sau giảm của dịch vụ khách chốt trong kỳ. **"Đã chốt,
  chưa thực hiện"** = đã chốt, chưa làm xong, chưa huỷ, số hiện tại (`doc/da_chot.py`).
  Chờ Tuyền: "chốt mới" có trừ dịch vụ chốt rồi huỷ không (hôm nay vẫn tính).
- **Đối chiếu tệp "Thống kê cuối ngày" của phòng khám**, bù ba chỗ thiếu trên `/bao-cao-tai-chinh`:
  - *Giá gốc − giảm giá − trả lại = doanh thu thuần* (`doc/gia_goc.py`). Sổ không đổi; mỗi dòng sổ
    tách làm ba phần. Dịch vụ giảm 100% và trả trước không có dòng sổ nên không vào bảng.
  - *Bảng theo từng thu ngân* (`doc/theo_thu_ngan.py`): tiền mặt / từng tài khoản / tổng, đếm khách
    (dịch vụ) hoặc đơn (thuốc). Tiền thu tính cho người thu phiếu, tiền hoàn/huỷ tính cho người bấm.
  - *Nợ thu được*: đọc cùng hàm `doc_so_no_ky` với báo cáo cuối ngày.
- **Làm nốt theo tệp ấy và SKB v2 (Tuyền 22/12: "làm hết đi, lên staging mà"):**
  - *Thu ngân tự đối chiếu ca* (`doc/bang_thu_quay.py`, tab Lịch sử): tiền mặt / từng tài khoản của
    chính mình; quản lý, kế toán, trưởng ca xem mọi người. Phạm vi vẫn do `pham_vi_doc_so_thu`.
  - *Tiền lẻ đầu ca* (`ghi/tien_le_dau_ca.py`, bảng chỉ thêm `tien_le_dau_ca`): không phải tiền thu,
    không vào sổ nào, không bắt buộc. Ngăn kéo phải có = tiền lẻ + tiền mặt thực thu của người ấy, ca
    ấy. Không phải kiểm két cũ (đã tắt 03/12): không đếm, không chốt, không chặn ai.
  - *Báo cáo cuối ngày*: bấm số ra từng khoản, số phiếu cạnh số tiền, miễn phí cả phiếu, tiền cần
    hoàn khách, bảng theo từng thu ngân (cả Excel). Hoàn tác lần thu bắt buộc lý do.
  - *Thu hộ xét nghiệm* (`xet_nghiem/bao_cao_thu_ho.py`): khoảng ngày, gom theo tên xét nghiệm và
    đơn vị nhận mẫu. Vẫn là sổ riêng, không vào doanh thu.
  - *Vận hành một ngày* (`services/van_hanh/`, tab Vận hành của `/reports`): trước ca, trong ca, bác
    sĩ × ca, bác sĩ × dịch vụ, trả kết quả của ngày khám liền trước.
  - *Để lại:* bước duyệt trước khi hoàn tiền và giá tái khám (chờ Tuyền); đối soát sao kê từng tài
    khoản (M2.3) mới có số phía phần mềm, chưa nhập sao kê ngân hàng; hoá đơn điện tử.
- **Thử bằng cách tua ngày** (`./scripts/tua-ngay.sh <số tuần>`, chỉ DB thử/staging: đẩy mọi mốc
  giờ lùi N tuần nên "hôm nay" thành N tuần sau). Bốn lỗi chỉ lộ ra khi sang ngày khác, đã sửa:
  báo cáo tuần/tháng chỉ tính ngày đầu (năm cửa đọc `den` từ `tu`; canh ở
  `test_tham_so_cua_khong_trung_ten.py`) · kỳ vắt qua ngày bật sổ báo "Lệch" giả (nay cân từ mốc
  và nói rõ sổ bắt đầu từ lúc nào, M4) · màn ví hiện số lúc đầu, cả khách đã tiêu hết (nay hiện
  số còn dùng được) · màn check-out ghi "hoàn tất" khi khách còn nợ (nay có dòng "Khách còn nợ").

### Soát trước PR chung, 22–23/12 — đã sửa và việc mang sang

- **Đã sửa, mỗi lỗi một bài test đỏ trên bản cũ** (`test_tai_chinh_ghi_dung_db.py`,
  `test_tai_chinh_man_hien_dung_db.py`, `test_tai_chinh_luat_nho.py`): trả bằng ví bị đếm là tiền
  mới · khách đang ngồi bị tính là nợ · hai lượt cùng hiện một số ví · hoàn ví bấm hai lần ra hai
  phiếu · hoàn tác rồi làm lại thành bán hai lần · phòng bật "Nhận tại phòng" thì quầy mất nút
  "Khách không làm" · bù nợ vào phiếu chuyển khoản chưa về · đặt lại món mà số đã bù không nhả ·
  tiền theo dịch vụ mang sang hôm sau không vào ví · phiếu trừ tiền khám luôn báo "hoá đơn đã đổi".
- **Đã sửa ở lượt soát hai, 23/12** (`test_tai_chinh_soat_lan_hai_db.py`): quầy và bên ghi sổ khoá chéo
  nhau (bên ghi sổ nay có khoá riêng `khoa_so_nghia_vu`, `khoa_khach` chỉ còn cho lệnh tiêu ví) · nút
  "Hoàn cho khách" ghi 300k mà hoàn 500k khi lượt còn tiền thừa cũ · hoàn một phần làm số ví nhảy
  giữa các lượt · bảng nợ toàn phòng khám lộ cho người chỉ xem theo ca · ngày 9999-12-31 ra lỗi 500.
- **Lên prod (M11):** migration `20261221170000` khoá "Giữ lại" kiểu cũ trong khi code cũ còn chặn
  check-out vì tiền thừa → áp migration xong phải deploy NGAY (cả worker), ngoài giờ khám. Có phiếu
  kiểu mới rồi thì không lùi code về bản cũ được nữa.
- **Mang sang, không sai số tiền trong sổ:**
  - R3: người B hoàn phiếu người A thu thì ô tổng ở quầy và bảng "Theo thu ngân" quy cho hai người
    khác nhau.
  - R5: dịch vụ miễn phí 100% trước khi làm chưa vào cột Giảm giá của báo cáo.
  - Tiền khám trả dư (đã thu phí khám rồi bác sĩ đổi sang dịch vụ khám rẻ hơn) nằm đúng ở ví, nhưng
    hoàn tiền mặt phải vào phiếu thu và gõ số lượng lẻ (200k của 300k = 0,666667).
  - Mở lại lần khám khi phần dư ấy đã trả cho lượt khác: chưa có câu báo riêng.
  - Hoàn tay trên phiếu phần đã bù nợ, trong khi ví còn dương nhờ lượt khác: phần bù nhả ra, nợ hiện
    lại ở quầy (không mất tiền).
  - Ô "Tiền thừa" ở quầy tính theo từng dòng hoá đơn, chưa trừ phần ví đã tiêu: có thể hiện 300k khi
    Nợ và ví ghi 50k; bấm hoàn thì máy chủ chặn 409. Nút "Hoàn cho khách" sau khi bỏ món cũng vậy.
  - Số trên nút "Hoàn cho khách" là số lúc vừa bỏ món; người khác bỏ hoặc hoàn tiếp trong lúc hộp còn mở
    thì nút chưa đổi theo (đường này chưa gửi `da_thay` như hoàn ví; không bao giờ quá số đã thu).
  - Bỏ liền hai món: hộp kết quả chỉ giữ món sau, món trước mất nút Hoàn tác tại chỗ.
  - Hoàn tiền thừa cho dịch vụ mang sang qua nhiều lượt khoá lượt thứ hai sau khoá ví: hai nhân viên bấm
    đúng lúc thì một người phải bấm lại (giao dịch huỷ trọn, không sai tiền).
- **Chờ Tuyền:** 6 khách prod có ví từ trước khi bật sổ (tổng 2.760.000đ) nạp vào ví hay rà tay (M2) ·
  tên món trên hoá đơn xuất sau khi bù nợ (R6) · hoàn chuyển khoản tính ngày
  lập hay ngày chi (T3) · "chốt mới" có trừ món huỷ (T4) · trả lại cả phiếu thuốc mới trả một phần.

**Sửa mười lỗi soát cuối, 23/12** (`test_tai_chinh_sua_loi_2312_db.py`,
`test_tai_chinh_sua_loi_2312_goi_thuoc_db.py`; migration `20261224100000`):

1. Sửa bảng giá không còn đổi khoản cũ: giá chụp lúc làm xong (`service_order.gia_luc_xong`, `luot_phi_kham.don_gia`).
2. Lượt mở trước ngày bật sổ, làm xong sau đó: vào doanh thu (xem mốc `DAU_KY` ở chặng 2).
3. Gói liệu trình giảm giá hoặc trả thiếu: buổi tính theo tiền khách thật trả (`lieu_trinh_gia_buoi`).
4. Trả trộn: tiền mặt vào két lúc lập phiếu, phần chuyển khoản vào lúc tiền về.
5. Doanh thu buổi dùng tiền trả trước theo cùng giá ấy, không theo đơn giá niêm yết.
6. Xoá nợ áp theo từng món, không tràn sang món khác của lượt.
7. Trả thuốc nhiều đợt xen hoàn tiền: mỗi viên chỉ hoàn một lần.
8. Hoàn tác lần thu chỉ trong ngày (M7).
9. Tệp hoá đơn MISA: một khoản tiền xuất một lần (`hoa_don_tien_vi.py`). Tiền của món đã bỏ ở lại hoá đơn
   gốc, phiếu Ví dùng tiền ấy không xuất nữa; tiền khách nạp dư thì xuất khi dùng. Giới hạn: dùng tiền ấy trả
   món sau rồi bỏ nốt và nhận lại tiền mặt thì hoá đơn gốc vẫn còn — kế toán tự giảm.
10. Chuyển khoản chưa về không thành tiền ví của gói.

Hộp hỏi "Hoàn tác lần thu" (`doc/xem_truoc_hoan_tac.py`): trả trộn chờ xác minh thì bảo trả lại phần tiền mặt
đã cầm (trước ghi "Chưa nhận tiền"); phiếu Ví thì tiền tự về ví, không bảo trả tiền mặt.

Két (tiền lẻ đầu ca): quản lý luôn thấy khối này ở tab Lịch sử, kể cả khi chưa thu ngân nào ghi.

Soát lượt hai và bấm thật, 23/12 (test `test_tai_chinh_soat_lan_hai_db.py`, `test_tai_chinh_goi_giam_gia_db.py`):

- Giá lúc làm xong do trigger ghi, nên mọi đường làm xong (kể cả lấy mẫu gửi đối tác) đều giữ giá.
- Trả trộn, tiền mặt tính cho người LẬP phiếu, chuyển khoản tính cho người xác nhận.
- Trả trộn chờ chuyển khoản hoặc huỷ lúc chờ: hiện đủ ở Lịch sử giao dịch, Hoá đơn, tệp Excel, Báo cáo cuối ngày
  (`doc/lan_thu_trong_khung.py`, `doc/tien_da_nhan.py`, `doc/theo_nguoi_thu.py`). Việc còn tồn chỉ ghi phần chuyển khoản.
- Ô "Phiếu huỷ" đếm đúng những phiếu làm nên số tiền huỷ.
- Gói trả trước không giảm giá và không trả thiếu được, nên không có ca hoàn sai theo giá giảm.
- Trả trộn đổi hẳn sang tiền mặt: phần tiền mặt nhận thêm tính cho người xác nhận (`doc/giu_tien_mat.py`).
- Lịch sử giao dịch: chuyển khoản về ca khác, ngày khác thì mỗi khung chỉ ghi phần của mình, kèm chữ "còn … tính cho ca, ngày hoặc người thu khác".
- Bản in của phiếu đã huỷ có chữ "PHIẾU ĐÃ HUỶ".
- `finance_gate` và bảng quầy đọc cùng giá lúc làm xong với hoá đơn.

Giới hạn còn lại:

- Việc làm xong trước khi áp migration `20261224100000` không có giá chụp, vẫn đọc bảng giá hiện hành.

- Quản lý hoàn tiền thì khoản hoàn tính cho quản lý, không trừ vào ngăn kéo của thu ngân đã đưa tiền.
- Phiếu trả trộn cũ được tính lại theo luật mới: tiền mặt về ngày lập phiếu, nên số của ngày cũ có thể đổi.
- `theo_hang_hoa_service.py` chỉ đọc phiếu đã thu đủ: hàng của phiếu trả trộn vào báo cáo khi chuyển khoản về.

**Ngoài kế hoạch này** (giai đoạn 3–5 của lộ trình, làm sau khi khối này đứng): người tham gia
dịch vụ (`tham_gia_dich_vu`, S8), doanh thu quy thuộc, chi phí và hiệu quả.

---

## 7. Chín kịch bản = chín bài test (tên test ghi trong PR)

| # | Diễn biến | Đúng phải ra |
|---|---|---|
| KB1 | Chị A: phiếu 3.000k, giảm 300k, CK 2.700k; khám, siêu âm xong; OGTT huỷ; hoàn 400k | DT 1.800k · thực thu 2.300k · ví 500k · nợ 0 · cân |
| KB2 | Hôm nay CK 1.080k cho siêu âm mai | Hôm nay DT 0, nhận trước 1.080k; mai DT 1.080k, không tiền vào |
| KB3 | Làm xong 2.000k, khách trả 1.500k | DT 2.000k · tiền 1.500k · nợ 500k |
| KB4 | Hôm sau trả nợ 500k | DT 0 · tiền 500k · nợ −500k |
| KB5 | Chuyển 400k sang chờ hoàn hôm nay, mai chi | Hôm nay tiền ra 0, chờ hoàn 400k; mai tiền ra 400k, ví không trừ lần hai |
| KB6 | Siêu âm xong hôm qua, hôm nay khách trả lại, tiền giữ trong ví | Hôm qua giữ nguyên; hôm nay giảm trừ 1.080k, ví +1.080k |
| KB7 | Hoàn tác "làm xong" hôm sau | Dòng đảo ngày hoàn tác; ngày làm xong không đổi |
| KB8 | Thu thuốc 500k, hôm sau khách trả 200k qua phiếu kho | DT thuốc 500k; hôm sau giảm trừ 200k, ví +200k; khi chi thì tiền ra 200k |
| KB9 | Liệu trình 5 buổi × 600k trả trước; làm 2 buổi; dừng | Ngày trả: DT 0, nhận trước 3.000k; mỗi buổi DT 600k; dừng: 1.800k về ví hoặc hoàn |

Mỗi test kiểm thêm: mở lại ngày cũ số không đổi; phương trình cân = 0.

**Chặng 0 đã viết** (`src/tests/services/test_tai_chinh_kb_*_db.py`, khung `src/tests/tai_chinh_kb.py`):
mỗi KB chạy ba lần, một lần một lớp đọc (`tai_chinh/doc/`), `xfail(strict=True)` tới khi chặng của
lớp ấy xong. Việc mang sang:
- KB1: **xong 22/12** — có bước hoàn 400k; tiền vào 2.700k, tiền ra 400k, DT 1.800k, ví 500k.
- KB9 làm buổi bằng SQL đặt trạng thái (khuôn bộ test liệu trình, không phát `service.completed`)
  → chặng 2 đổi sang lệnh làm xong thật trước khi gỡ `xfail`.
- Chưa có KB cho phí khám (M1) — các KB để phí khám 0đ → thêm ở chặng 2.
- KB3 và KB4 gộp một test (`test_kb3_kb4_tra_thieu_roi_hom_sau_tra_no`): **22/12 dựng lại đúng
  chữ** — một dịch vụ 2.000k làm xong, trả 1.500k. Ca "thu đủ rồi BS thêm dịch vụ" giữ thành bài riêng.
- Khung kiểm bắt `NotImplementedError` cả ở bước chạy bên nhận lẫn bước đọc — khi chặng 2/3 thêm
  bên nhận, chỉ bọc lời gọi hàm đọc để lỗi ở bên nhận không bị coi là "chưa làm".
- (Soát 1b-B, 21/12) Lịch sử quầy, cách xem "sổ của tôi" (`scope_actor`):
  - danh sách lọc theo GIỜ TẠO phiếu, còn tiền tính theo giờ tiền về;
  - ví dụ: chuyển khoản lập trong ca A nhưng xác minh ở ca sau thì vẫn hiện ở ca A, nhưng không vào ô tổng của ca nào.
  - Việc của 1c: 1c ghi quầy và ca lúc tạo phiếu (`payment_cycle.quay_thu_id`, `gio_ca_hieu_luc`). Khi đó chốt một luật "tiền của ai, ca nào" cho cả danh sách lẫn ô tổng.
- (1c, 21/12) Đã làm ở 1c:
  - sổ `payment_cycle_doi_tai_khoan` (trigger ghi; dòng tiền dùng tài khoản lúc xảy ra);
  - `gio_ca_hieu_luc` (5 màn xem ngày cũ đọc giờ ca của ngày đó);
  - `quay_lap_phieu`, một bảng phụ ghi lúc tạo phiếu thu/hoàn: cơ sở người thu đang làm, ca, trạm theo lịch trực, nguồn. Dùng bảng phụ thay cho cột trên `payment_cycle` để khỏi sửa hai trigger guard.
- (1c) Mang sang chặng 4 (một báo cáo):
  - mọi chỗ suy cơ sở của phiếu cùng chuyển sang `coalesce(quay_lap_phieu.co_so_id, cơ sở của lượt)` một lần. Hiện có 17 chỗ `coalesce(v.location_id, ah.location_id)` trong 4 tệp; đổi một chỗ là hai luật;
  - chốt luật ca: danh sách theo ca lập phiếu hay theo giờ tiền về. Chờ Tuyền.
- (1c) Sổ đổi tài khoản không có người đổi (trigger không biết). Người đổi nằm ở sự kiện `payment.receiving_account_changed` / `payment.method_changed`.
- (1c) Các lần đổi tài khoản qua "đổi hình thức" trước 21/12 không có cũ/mới nên không nạp lại được. Tài khoản lúc thu của các phiếu ấy vẫn là tài khoản hiện tại.
- (Soát 1b-B) `su_viec_trong_khung` đọc dòng tiền của cả phòng khám trong khung, rồi mới lọc phiếu bằng Python.
  - Khung một ngày thì nhẹ.
  - 1b-E (báo cáo, khoảng dài) phải đo lại; nếu chậm thì truyền danh sách `payment_cycle_id` xuống SQL.
- (Soát 1b-B) `LichSuThu.tsx` có nhãn "Còn lại" và số gốc gạch ngang trên dòng khách. Từ 1b-B các số này tính trong khung đang xem (không còn là "mọi lần đã thu"). Đổi chữ trên màn là cổng 3: gom vào bản mẫu màn của chặng 4–5 cho Tuyền duyệt.

## 8. Không được làm

- Không sửa dòng sổ cũ, không xoá; sai thì dòng đảo.
- Không thêm hàm thứ hai cho một câu hỏi tiền "cho màn này".
- Không lấy `completed_at`, `exam_completed_at` làm mốc doanh thu (bị đưa về trống, không có sự
  kiện đảo).
- Không thêm hàm vào tệp đã quá trần (`payment_service.py` 2.503 dòng, `quay_thu_service.py`
  1.686, `bao_cao_cuoi_ngay_service.py` 1.503, `bill_service.py` 1.351, `hoan_tac_service.py`
  1.319): viết ở `tai_chinh/`, tệp cũ chỉ thêm một dòng gọi.
- Không đổi màn nhân viên đang dùng khi Tuyền chưa xem bản mẫu.
- Không đưa tên, SĐT khách thật vào test.

## 9. Vì sao bản này khác concept cũ (rút kinh nghiệm "khó đọc")

Concept 17/12 đúng nội dung nhưng trộn lý thuyết, số dòng code và câu hỏi trên một trang 15
mục với 6 bộ mã (NL, R, T, L, Q, S). Bản này: một trang đầu (mục 0) đủ hiểu cả khối; chỉ một
bộ mã (KB cho kịch bản, M cho câu mở); lý thuyết chỉ còn ở dạng kịch bản có số; tầng code ở
mục 4–6 cho người code.
