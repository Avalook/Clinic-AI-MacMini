# Kế hoạch: gộp Kiểm đầu ca / Kiểm cuối ca thành "Kiểm kê" (08/12/2026)

**Mức 3.** Việc này có migration, đụng tồn kho (mỗi lần chốt ghi `ADJUST`), đụng báo cáo cuối ngày, và đổi màn nhân viên đang dùng. Code chỉ bắt đầu sau khi Tuyền duyệt bản này.

## Tuyền muốn

- Bỏ hai tab Kiểm đầu ca / Kiểm cuối ca, thay bằng **một tab "Kiểm kê"**.
- Kiểm **bất cứ lúc nào** trong ngày, **nhiều lần**.
- Lần đầu trong ngày là **kiểm đầu ngày**, lần cuối là **kiểm cuối ngày**. Hai nhãn này máy tính ra, không lưu.
- Mỗi lần có thể có **nhiều bản sửa**. Bản sửa được **thêm vào**, không đè bản trước.
- Các lần nằm trong **toggle** (thu gọn / mở) cho đỡ rối mắt.

## Tuyền đã chốt (08/12)

| # | Câu hỏi | Chốt |
|---|---|---|
| Q1 | Ngày chỉ có một lần kiểm | Lần đó vừa là đầu ngày vừa là cuối ngày |
| Q2 | Đã có lần sau chốt, muốn sửa lần trước | Cho thêm bản sửa nhưng **chỉ ghi số**, không đổi tồn (tồn đã theo lần sau). Không khoá. |
| Q3 | Báo cáo các ngày trước khi đổi | Giữ cách tính cũ (đầu ca / cuối ca). Cách mới áp từ ngày đổi. |

## Thiết kế

### Dữ liệu (1 migration, chỉ thêm, không sửa dòng cũ)

- `kiem_ke_ca.loai` thêm giá trị `'KIEM_KE'` vào CHECK. Phiếu cũ `DAU` / `CUOI` / `DOT_XUAT` giữ nguyên làm lịch sử.
- Cột `ca` vẫn bắt buộc. Lần kiểm mới ghi `ca = ca_cua_gio(lúc tạo)` để làm thông tin phụ. Nhờ vậy sự kiện chuông, nhãn sổ và báo cáo theo ca không vỡ.
- Ràng buộc mới: **mỗi cơ sở chỉ một lần kiểm `KIEM_KE` đang NHÁP** (unique một phần `WHERE loai='KIEM_KE' AND trang_thai='NHAP' AND phieu_truoc_id IS NULL`). Bấm "Kiểm kê mới" khi đã có nháp thì mở lại nháp đó. Hai người cùng bấm cũng chỉ ra một phiếu, thay cho `ON CONFLICT (location, ngay, ca, loai)` hiện nay.
- Bản sửa: dùng nguyên cơ chế có sẵn (`phieu_truoc_id`, `phien_ban`, trigger `kiem_ke_ca_phien_ban_hop_le`). Đã là "thêm hàng mới, không ghi đè".

### Thứ tự lần trong ngày (tính ra, không lưu)

- Một **lần** = một phiếu gốc (`phien_ban = 1`) `KIEM_KE` đã chốt. Số của lần lấy từ **bản sửa mới nhất đã chốt** của chuỗi.
- Thứ tự lần xếp theo `chot_luc` của phiếu gốc. Bản sửa không đổi thứ tự.
- Đầu ngày = lần sớm nhất, cuối ngày = lần muộn nhất (Q1: một lần thì là cả hai).
- Phiếu nháp chưa chốt không tính.

### Tồn kho

- Chốt một lần vẫn ghi `ADJUST` đúng bằng lệch ngay lúc chốt, như hiện nay.
- **Q2:** bản sửa của một lần cũ khi đã có lần sau chốt thì ghi số, **không** ghi `ADJUST`.
  - Hiện nay trường hợp này bị chặn cứng (hoàn tác bị chặn ở S:1677, sửa số ở S:1221), trái luật "thao tác nào cũng hoàn tác được".
  - Cách mới: cho tạo bản sửa và ghi số. Dòng nào đã có lần kiểm sau thì vào `chua_ap` với lý do "đã có lần kiểm sau", không áp.
  - Hàm `_co_kiem_sau` (S:1265) đang làm đúng việc chống áp hai lần. Giữ nó làm điểm quyết định duy nhất.

### Báo cáo cuối ngày (`kiem_trong_khoang`, `ghep_ton_ca`)

- Từ **ngày đổi** trở đi: đầu/cuối ngày lấy theo thứ tự lần ở trên.
- Trước ngày đổi: giữ nguyên câu cũ, tức `DAU` sớm nhất / `CUOI` muộn nhất theo (ngày, ca), và `DOT_XUAT` không tính (Q3).
- Ngày đổi lưu một chỗ (cấu hình `clinic_settings`), không viết cứng trong code.
- Báo cáo xem theo **một ca**: hiện các lần kiểm có `chot_luc` nằm trong khung giờ ca đó. Lần đầu và lần cuối của khung là đầu/cuối ca.

### Màn (`KiemKeCa.tsx`, `KhoThuoc.tsx`)

- Hai tab "Kiểm đầu ca" và "Kiểm cuối ca" → một tab **"Kiểm kê"**.
  - Link cũ `?tab=kiem_dau`/`kiem_cuoi` và link "Xem bảng kiểm kê đầu – cuối ca" ở báo cáo hàng hoá trỏ sang tab mới.
- Đầu tab có nút **[Kiểm kê mới]**, hoặc **[Tiếp tục lần đang nháp]** nếu đã có nháp.
- Danh sách các lần trong ngày, mỗi lần là một **toggle**:
  - Tiêu đề toggle: "Lần 1 · 08:12 · Đầu ngày · 3 lệch · 2 bản sửa".
  - Mở toggle: bảng đếm của bản mới nhất, kèm các bản sửa trước (toggle con, chỉ xem).
  - Mặc định chỉ mở lần đang nháp, hoặc lần mới nhất.
- Nút "Dùng số cuối ca trước" → **"Chép số lần kiểm gần nhất"**. Chép từ lần chốt gần nhất, kể cả của hôm trước. Phần đã đi sau lúc chốt lần đó vẫn tính là phát sinh, như hiện nay.
- Nhắc (không chặn bán): "Hôm nay chưa kiểm kê lần nào", thay cho "thiếu đầu ca / ca trước thiếu cuối ca".

## Ca biên đã soát và cách xử lý

| # | Ca biên / xung đột | Xử lý |
|---|---|---|
| 1 | Hai người cùng bấm "Kiểm kê mới" | Unique một nháp mỗi cơ sở, người thứ hai mở chính nháp đó |
| 2 | Nháp bỏ dở qua đêm | Nháp thuộc ngày tạo. Hôm sau màn báo "còn nháp ngày 07/12": chốt tiếp hoặc huỷ nháp (có lý do). Số từng dòng đã có `dem_luc` nên mốc đúng. |
| 3 | Một ngày chỉ một lần | Vừa đầu vừa cuối (Q1) |
| 4 | Sửa lần cũ khi đã có lần sau | Thêm bản sửa, chỉ ghi số, dòng vào `chua_ap` (Q2). Hết khoá cứng. |
| 5 | Kiểm một phần (`mot_phan`) | Đầu/cuối ngày tính **theo từng thuốc/lô**: lần sớm nhất / muộn nhất có đếm thuốc đó. Lần đầu chỉ đếm 10 thuốc thì 46 thuốc kia không thành "chưa kiểm". |
| 6 | Lần kiểm sát nửa đêm (23:5x) | Thuộc ngày của `chot_luc` theo giờ Việt Nam (luật 8) |
| 7 | Ngày cũ có phiếu đột xuất | Không đổi số báo cáo ngày cũ (Q3) |
| 8 | Sự kiện chuông `pharmacy.stocktake_mismatch` mang `ca` / `loai` | Giữ trường. `loai='KIEM_KE'`, thêm nhãn "Kiểm kê" ở `chuong.py`, `audit_labels.py`, `theo_doi_thuoc_service._LOAI_KIEM`, `lech_kiem_ke_service` |
| 9 | Kiểm KHO (`phieu_kho` loại KIEM) | Không đổi. `_co_kiem_sau` vẫn nhìn cả hai. |
| 10 | Phiếu cũ trước 31/10 chưa ghi sổ | Giữ nhánh `dieu_chinh_theo_kiem_ke`, không xoá |
| 11 | `kiem_ke_ca_service.py` 1803 dòng (đã quá trần) | Code mới viết ở module mới `services/kiem_ke/` (thứ tự lần, mở nháp, báo cáo theo lần). File cũ chỉ thêm dòng gọi. |
| 12 | Excel "Kiểm ca quầy" | Mỗi lần một trang tính. Tên trang là "Lần N HH:MM". |
| 13 | Màn nhân viên đang dùng đổi bố cục | Báo trước. Kịch bản bấm trên staging trước khi lên prod. |

## Đường cũ → xử lý (luật 2)

- Tạo phiếu `DAU` / `CUOI` mới: máy chủ từ chối (409 "Đã chuyển sang Kiểm kê"). Phiếu cũ vẫn đọc được, vẫn thêm bản sửa được.
- `nhac_thieu_kiem` theo ca → thay bằng nhắc theo ngày. Trường API cũ bỏ cùng PR, sửa kiểu `Nhac` theo.
- `dung_so_cuoi_ca_truoc` → đổi thành chép lần gần nhất, cùng cửa API đổi tên. Route Next cập nhật danh sách trắng.

## Chia PR

1. **Migration + máy chủ** (thứ tự lần, nháp duy nhất, bản sửa chỉ ghi số, báo cáo theo lần sau ngày đổi). Test ca biên 1–7 trước, thử ngược phải đỏ.
2. **Màn** (tab Kiểm kê, toggle, nút chép, nhắc, link cũ, Excel). Bấm thật 375 / 1280.
3. Lên staging cùng đợt với việc Khách trả thuốc sang QUẦY và bản sửa nút chép số. Tuyền bấm theo kịch bản rồi mới lên prod.

## Chưa biết, phải đo trước khi code

- Số phiếu `DOT_XUAT` trên prod (chỉ đọc), để biết ngày cũ có bao nhiêu phiếu đột xuất.
- Báo cáo hàng hoá ở màn `/reports` có xuất cột kiểm kê ra Excel không.

## Khi code (08/12) — chỗ khác bản đã duyệt, kèm lý do

1. **Không lưu "ngày đổi" vào `clinic_settings`.** Ngày nào chưa có lần KIEM_KE thì
   báo cáo chạy nguyên SQL cũ — Q3 đạt mà không có thêm một cài đặt phải giữ khớp.
   Khoảng ngày có cả phiếu cũ lẫn lần mới: đầu ưu tiên phiếu DAU cũ, cuối ưu tiên
   lần mới (`services/kiem_ke/bao_cao.chon_dau_cuoi`).
2. **Ngày / ca của một lần = lúc MỞ lần** (cột `ngay`, `ca`), không theo `chot_luc`
   như mục 6 ở trên. Thứ tự giữa các lần trong ngày vẫn theo giờ chốt của lần gốc.
   Lần nháp bỏ quên qua đêm: chưa có số thì tự dời sang hôm nay; đã có số thì giữ
   ngày cũ và màn nhắc "chốt hoặc xoá số".
3. **Q2 làm bằng cờ `chi_ghi_so`** trên bản sửa (Postgres ép: bản sửa của phiếu còn
   điều chỉnh tồn phải chỉ ghi số; bản chỉ-ghi-số không bao giờ điều chỉnh). Lần MỚI
   NHẤT còn điều chỉnh thì vẫn "hoàn tác trước rồi sửa" như cũ.
4. **Đường cũ:** hàm `mo_phieu`, `dung_so_cuoi_ca_truoc`, `nhac_thieu_kiem` đã xoá
   khỏi máy chủ; test dựng phiếu cũ bằng `src/tests/kiem_ca_cu.py`. Cửa
   `POST /pharmacy/kiem-ke-ca` nhận `loai` cũ → 409 "tải lại trang".
5. **Màn:** không tự tạo lần mới khi mở tab (chỉ khi bấm "Kiểm kê mới"); mở sẵn lần
   đang nháp, không thì lần mới nhất. Lần thứ mấy / nhãn đầu-cuối ngày / cách sửa
   (`cach_sua`: THUONG · CHI_GHI_SO · PHAI_HOAN_TAC) do máy chủ tính ở
   `services/kiem_ke/danh_sach.py`; màn chỉ vẽ. Excel: mỗi lần xuất một trang "Kiểm kê
   lần N" (bảng đang mở) — chưa xuất gộp nhiều lần trong một tệp.
6. **Phát hiện khi bấm thử (chưa sửa, ngoài phạm vi):** hoàn tác phiếu khách trả ghi
   sổ bằng `ADJUST` (`khach_tra_thuoc/hoan_tac.py`), mà kiểm kê bỏ qua ADJUST khi tính
   "sổ lúc đếm" → nếu khách trả + hoàn tác rơi giữa lúc đếm và lúc chốt thì ra lệch giả.
