# Kế hoạch: chỉ bán thuốc có lô thật ở quầy / kho (Mức 3 — chờ Tuyền duyệt)

Soạn 30/11/2026. Chưa có dòng code nào.

## Tuyền đã chốt (30/11)

1. Danh mục & giá chỉ là **menu**. Có bán được hay không là do **lô ở quầy / kho** quyết định.
2. Chặn **hẳn**, chặn ở máy chủ và database, không chỉ lọc trên màn hình.
3. Xoá hẳn nút **"+ Thuốc ngoài danh mục"** ở bàn khám.
4. Lần thu nhiều thuốc mà một thuốc hết hàng: **chỉ khoá dòng đó**, các dòng khác thu bình thường.
5. Giữ luật 16/11: thu tiền thuốc là giao luôn. Quầy thiếu thì máy tự lấy phần còn lại ở kho.
6. Luật 24/09 "thuốc gõ tay thì tự thêm vào danh mục" là **sai**, bỏ hẳn. Bàn khám chỉ chọn
   được thuốc đang có lô ở kho hoặc quầy, và máy chủ ép luật này. Kê thuốc hết hàng: bị từ chối.
   Danh mục prod đang có 40 thuốc tự tạo theo luật cũ. Việc dọn (gộp với thuốc thật hoặc xoá)
   là việc dữ liệu, làm trên màn.
7. Thuốc khách mua ngoài: chưa có luật, **không làm gì thêm** (Tuyền 30/11: "không làm thừa").

## Luật bị bỏ

`tu_giao_khi_thu.py` và `pharmacy_service._giao_tu_chon_lo` đang chạy theo câu "cả quầy lẫn kho
thiếu thì VẪN GIAO, ghi sổ chờ gán lô — thu tiền không bao giờ bị chặn vì kho" (27/10, 16/11).
Hệ quả trên prod từ 14/11: 21 dòng giao mà không trừ lô nào. Androgel gói còn tự đẻ thêm nợ: 58 gói
nợ cũ giữ hết 58 gói trên kệ, nên mỗi lần bán mới lại thành nợ.

## Thay đổi lớn nhất

Hiện tại máy **thu tiền xong mới giao**. Nếu chỉ chặn ở bước giao, khách sẽ trả tiền cho dòng
không giao được. Vì vậy dòng hết hàng phải bị **loại khỏi hoá đơn trước khi thu**. Chặn ở bước
giao chỉ còn là lưới an toàn thứ hai.

## Việc làm

**Bước 0. Việc dữ liệu (kho / Tuyền làm trên màn, phải xong trước khi bật chặn):**
gán lô A05242 cho 18 dòng Androgel gói đang nợ; xử lý 1 dòng Dermolivo gel (gel thật thì nhập lô,
kê nhầm viên đặt thì sửa đơn).

**PR 1. Máy chủ (backend):**
- Thêm một hàm duy nhất trả lời câu "thuốc này còn dùng được bao nhiêu ở cơ sở này", đặt trong
  module mới `services/thuoc/het_hang.py`. Số này = tồn quầy + kho, trừ phần đang giữ cho chuyển
  khoản chờ xác minh, trừ phần nợ chờ gán lô. Ba chỗ cùng gọi hàm này: kê đơn, hoá đơn quầy, giao.
  (Luật 1: một câu hỏi — một hàm.)
- Hoá đơn (`bill_service.ghep_thuoc`): dòng hết hàng **không cộng tiền**, không khoá cả hoá đơn.
  Trả kèm cờ `khoa` và `ly_do_khoa` cho màn hiện.
- Giao (`_giao_tu_chon_lo`): thiếu sau khi đã lấy quầy rồi kho thì **từ chối**. Bỏ đường ghi nợ
  (`_giao_khong_lo`). Áp cả cho nút Giao tay.
- Kê đơn (`luu_don_thuoc`, `luu_don_chua_ky`, `quay_thuoc_service.luu_dong_them`): dòng **mới**
  hoặc dòng **đổi sang thuốc** đang hết hàng thì trả 422 kèm tên thuốc. Dòng đã kê từ trước thì
  vẫn sửa được.
- Bỏ đường tự tạo thuốc trong danh mục khi kê ngoài danh mục (`dinh_chinh_don._ma_kho`). Dòng đơn
  không có thuốc trong danh mục thì bị từ chối.
- Trigger database: **không đổi**. Cửa "quầy thiếu thì lấy kho" giữ nguyên. Cửa gán lô giữ lại
  cho tới khi hết nợ cũ, sau đó gỡ bằng một migration riêng.

**PR 2. Màn hình (đổi màn nhân viên đang dùng — báo trước):**
- Bàn khám: xoá nút "+ Thuốc ngoài danh mục".
- Quầy thu (`/thu-ngan/thuoc`, `/thu-ngan/dich-vu`, bán lẻ, `/cashier/board`): dòng hết hàng bị
  xám và khoá, hiện chữ **"Hết ở quầy và kho — không thu"**. Ô số lượng tự lưu bỏ qua dòng đó.
  Các dòng khác thu bình thường.

## Ca phải giả lập trước khi code (tiền / kho)

1. Khách lấy 3 thuốc, 1 thuốc hết hàng: tiền chỉ tính 2 dòng, kho trừ đúng 2 lô, dòng thứ 3 coi
   như khách chưa lấy (theo luật 26/11, đây không phải nợ).
2. Quầy còn 2, kho còn 3, khách mua 4: trừ 2 ở quầy + 2 ở kho (luật giữ nguyên).
3. Thu bằng chuyển khoản, chờ xác minh: hàng đã giữ cho lần thu này thì người khác không lấy mất.
4. Thu xong rồi hoàn tác: mọi lô về đúng số cũ.
5. Hai quầy thu cùng lúc giành lô cuối cùng: một bên thu được, bên kia dòng bị khoá, không ai
   thu tiền mà không giao được.
6. Bác sĩ sửa đơn cũ có thuốc nay đã hết hàng: vẫn sửa được, nhưng không thêm được dòng thuốc
   hết hàng mới.

## Kiểm

Test các ca trên trước, thử ngược phải đỏ. Khoảng 25 tệp test cũ sẽ phải sửa theo luật mới, vì
chúng đang kiểm luật "giao không lô" (danh sách nằm trong thân PR). Sau đó chạy CI máy một lần,
bấm thật ở cỡ 375 và 1280, rồi lên staging cho người thật bấm theo kịch bản, rồi mới lên prod.

## Rủi ro

- Các file chạm tới đều đã quá trần kích thước. Logic mới chỉ được viết ở module mới. Xoá
  `_giao_khong_lo` sẽ giúp hạ mốc.
- Nếu bật chặn trước khi gán lô 18 dòng Androgel, Androgel sẽ hiện **hết hàng** dù trên kệ còn
  58 gói.
- Sau khi bật, kho phải **bấm chuyển kho → quầy** đều đặn. Từ 21/11 tới nay không có phiếu nào;
  máy vẫn tự lấy từ kho nên không chặn nhầm, nhưng kiểm đầu ca sẽ lệch.
  **Đã đổi 08/12/2026 (Tuyền):** máy KHÔNG còn tự lấy từ kho — quầy thiếu thì dòng
  khoá, câu báo "kho còn N, chuyển kho → quầy" (nhánh `claude/chi-ban-tu-quay`).

Ước lượng: PR 1 khoảng 1 ngày làm và test, PR 2 khoảng nửa ngày, cộng thêm thời gian staging.
