# Deploy không gián đoạn (kiểu `xanh-lam`)

Deploy thường tạo lại api và giao diện tại chỗ, nên trong khoảng một phút ai bấm cũng
gặp lỗi 502. Kiểu `xanh-lam` dựng bản mới **chạy song song**, thử khoẻ rồi mới chuyển
khách sang; bản cũ vẫn phục vụ cho tới lúc ấy.

**Mặc định đang TẮT** (`thuong`). Chỉ bật khi staging đã rời VPS: lúc chuyển cần thêm
khoảng 1,5 GB RAM cho hai bản chạy cùng lúc.

## Bật / tắt

| Muốn | Làm trên VPS |
|---|---|
| Thử một lần | thêm `DEPLOY_KIEU=xanh-lam` vào đầu lệnh deploy |
| Bật hẳn | thêm dòng `DEPLOY_KIEU=xanh-lam` vào `.env.prod` |
| Tắt | xoá dòng ấy, hoặc `DEPLOY_KIEU=thuong` ở đầu lệnh |

Mọi chốt chặn cũ giữ nguyên: ghim SHA, giờ khám, chặn đè bản đang chạy.

Lần deploy ĐẦU TIÊN mang tính năng này vẫn phải là kiểu thường: bản đang chạy chưa mở
cổng đổi cấu hình cho Caddy. Bật sớm thì script dừng ngay, chưa làm gì (mã thoát 5).

## Nó làm gì

1. Kiểm điều kiện (Caddy đổi được đích, có bản cũ để quay về, đủ RAM). Thiếu → **dừng**,
   không âm thầm đổi sang kiểu có gián đoạn.
2. Dựng ảnh, chạy `api-moi` + `dashboard-moi`. Khách vẫn ở bản cũ.
3. Hai bản mới khoẻ, gọi được nhau, mở được trang đăng nhập → Caddy chuyển khách sang.
4. Theo dõi 60 giây (`XL_NGAM_GIAY`): cứ 5 giây gọi thật trang đăng nhập và API nối
   database của bản mới. Trượt hai lần liền, hoặc bấm **Ctrl-C** → về bản cũ. Bản mới hỏng
   lúc này thì khách thấy lỗi khoảng 10–30 giây. Nó **không** thấy được lỗi riêng của một
   màn; người deploy phải tự bấm thử trong 60 giây ấy.
5. Thay bản chính và các worker bằng bản mới, trong lúc khách ở bản tạm. **Từ đây đừng
   bấm Ctrl-C:** bước thay bị huỷ và script lùi về bản cũ (khách không mất phục vụ).
6. Chuyển khách về bản chính, chờ 30 giây (`XL_THAO_GIAY`) cho ai đang lưu dở, xoá bản tạm.

Bản tạm chỉ sống vài phút và tên container chính không đổi, nên Uptime Kuma, màn Ops và
các script dọn dữ liệu chạy như cũ.

## Khi có sự cố

| Thấy | Nghĩa là | Làm |
|---|---|---|
| `CHƯA LÀM GÌ` | thiếu điều kiện, prod còn nguyên | đọc dòng ngay trên nó |
| `BỎ BẢN MỚI: …` | bản mới hỏng, khách đã ở / về bản cũ | sửa mã rồi deploy lại |
| `khách VẪN Ở BẢN TẠM` (mã thoát 6) | bản mới đã chạy và đã ghi mốc, nhưng Caddy không chuyển về được | khách vẫn dùng bình thường; **đừng xoá** `dashboard-moi`, `api-moi`; kiểm Caddy rồi deploy lại |
| `KHÔNG CHẮC khách đã về bản chính` | bỏ bản mới nhưng không xác nhận được Caddy đã về | mở thử trang web; **đừng xoá** bản tạm; kiểm Caddy ngay |
| `còn bản tạm của lần deploy trước` | lần trước bị cắt ngang (máy tắt, bị giết) | script tự đưa khách về rồi mới dọn; không phải làm gì |
| `another ClinicAI deploy is active` nhưng không ai đang deploy | lần trước bị giết, khoá còn sót | chắc chắn không còn `deploy-backend.sh` nào chạy thì `rmdir /tmp/clinicai-deploy.lock`, rồi deploy lại |

**Luật của script: chưa chắc khách đã về bản chính thì không xoá bản tạm.** Lần deploy sau,
dù kiểu nào, đều đưa khách về trước. Nếu lúc ấy bản chính đang hỏng thì kiểu `xanh-lam`
dừng lại, còn kiểu `thuong` đi tiếp để sửa bản chính rồi mới đưa khách về.

Mất SSH lúc đang theo dõi: script quay về bản cũ, hoặc chạy nốt tới bản mới nếu lệnh được
gọi kiểu `ssh máy "lệnh"` (không có tín hiệu báo mất phiên). Mất SSH từ bước thay bản
chính: chạy nốt. Đọc lại ở `.deploy-xanh-lam.log`, cạnh tệp `.env.prod`.

Đường về cuối cùng: khởi động lại Caddy là khách về bản chính, vì đích không lưu ở đâu cả.
Phải chắc `dashboard` đang khoẻ trước khi làm.

## Những thứ nó KHÔNG che được

- **Migration phải chạy được với cả hai bản.** Có lúc hai bản cùng đọc ghi một database:
  thêm cột thì được; xoá hay đổi tên cột phải tách thành hai đợt deploy.
- **Việc nền chạy trễ một nhịp.** Trong vài phút theo dõi, api mới đã nhận khách nhưng
  worker (`su-kien`, `day-tep`) còn là bản cũ. Đợt nào thêm loại sự kiện mới thì worker cũ
  chưa biết xử lý — đợt ấy deploy kiểu thường.
- **Tab mở sẵn** đang ở bản giao diện cũ có thể phải tải lại trang khi bấm sang màn mới,
  hoặc bấm nút báo lỗi một lần rồi tải lại là được.
- **Tệp lớn đang tải lên** quá 30 giây đúng lúc chuyển có thể phải gửi lại.
- **Dựng ảnh vẫn tốn CPU của VPS**, nên vẫn deploy ngoài giờ khám.
- **Đổi phần Caddy trong `docker-compose.yml`**: Caddy bị tạo lại, có vài giây gián đoạn.
  Chỉ sửa `Caddyfile` thì không: tệp mới được nạp bằng reload lúc đưa khách về.

## Thử lại sau khi sửa

- CI: `src/tests/test_deploy_xanh_lam.py` (docker giả, vài giây).
- Trên Mac, Docker và Caddy thật: `./scripts/tests/thu-xanh-lam.sh` (khoảng 10 phút). Có
  người "bấm" liên tục suốt lúc deploy. Kết quả 25/12/2026:

| Ca | Lượt bấm | Lỗi | Request 6 giây lỗi |
|---|---|---|---|
| Bản mới tốt | 2.193 | 0 | 0 |
| Bản mới không khoẻ | 1.272 | 0 | 0 |
| Người bấm dừng lúc theo dõi | 1.388 | 0 | 0 |
| Bản chính hỏng sau khi chuyển | 6.430 | 0 | 0 |
| Lần trước bị giết giữa chừng, bản này hỏng | 1.633 | 0 | 0 |
| Lần trước bị giết giữa chừng, bản này tốt | 2.683 | 0 | 0 |
| Bản tạm hỏng khi đã có khách | 1.738 | 400 | 0 |
| Quay về đúng lúc Caddy mất cổng đổi cấu hình | 1.869 | 279 | 900 |
| Đối chứng: deploy kiểu thường | 665 | 164 | 672 |

Ca "bản tạm hỏng": khoảng 10 giây lỗi, từ lúc trang đăng nhập hỏng tới lúc khách về bản cũ.
Ca "mất cổng đổi" phải khởi động lại Caddy nên có khoảng 10 giây gián đoạn; đây là đường
cuối cùng, chỉ đi khi reload hỏng. Cột cuối đếm cả lần thử lại nên lớn hơn số người thật.

## Khi nào bỏ kiểu thường

Sau 5 lần deploy prod liên tiếp bằng `xanh-lam` không có 502, đặt nó làm mặc định và xoá
nhánh `thuong`; không giữ hai đường mãi.
