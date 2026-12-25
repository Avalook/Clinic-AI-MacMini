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
4. Theo dõi 60 giây (`XL_NGAM_GIAY`). Hỏng hoặc bấm **Ctrl-C** → về bản cũ ngay.
5. Thay bản chính và các worker bằng bản mới, trong lúc khách ở bản tạm.
6. Chuyển khách về bản chính, chờ 30 giây (`XL_THAO_GIAY`) cho ai đang lưu dở, xoá bản tạm.

Bản tạm chỉ sống vài phút và tên container chính không đổi, nên Uptime Kuma, màn Ops và
các script dọn dữ liệu chạy như cũ.

## Khi có sự cố

| Thấy | Nghĩa là | Làm |
|---|---|---|
| `CHƯA LÀM GÌ` | thiếu điều kiện, prod còn nguyên | đọc dòng ngay trên nó |
| `BỎ BẢN MỚI: …` | bản mới hỏng, khách đã ở / về bản cũ | sửa mã rồi deploy lại |
| `khách VẪN Ở BẢN TẠM` | bản chính đã khoẻ nhưng Caddy không chuyển về được | khách vẫn dùng bình thường; **đừng xoá** `dashboard-moi`; deploy lại |

Đường về cuối cùng: khởi động lại Caddy là khách về bản chính, vì đích không lưu ở đâu cả.
Phải chắc `dashboard` đang khoẻ trước khi làm.

## Những thứ nó KHÔNG che được

- **Migration phải chạy được với cả hai bản.** Có lúc hai bản cùng đọc ghi một database:
  thêm cột thì được; xoá hay đổi tên cột phải tách thành hai đợt deploy.
- **Tab mở sẵn** đang ở bản giao diện cũ có thể phải tải lại trang khi bấm sang màn mới.
- **Tệp lớn đang tải lên** quá 30 giây đúng lúc chuyển có thể phải gửi lại.
- **Dựng ảnh vẫn tốn CPU của VPS**, nên vẫn deploy ngoài giờ khám.
- Đổi chính Caddyfile hoặc `docker-compose.yml` của Caddy: Caddy bị tạo lại, có vài giây
  gián đoạn như trước.

## Thử lại sau khi sửa

- CI: `src/tests/test_deploy_xanh_lam.py` (docker giả, vài giây).
- Trên Mac, Docker và Caddy thật: `./scripts/tests/thu-xanh-lam.sh` (khoảng 6 phút). Có
  người "bấm" liên tục suốt lúc deploy. Kết quả 25/12/2026:

| Ca | Lượt bấm | Lỗi | Request 6 giây bị cắt |
|---|---|---|---|
| Bản mới tốt | 2.066 | 0 | 0 |
| Bản mới không khoẻ | 1.172 | 0 | 0 |
| Người bấm dừng lúc theo dõi | 1.370 | 0 | 0 |
| Bản chính hỏng sau khi chuyển | 5.980 | 0 | 0 |
| Đối chứng: deploy kiểu thường | 728 | 276 | 610 |

## Khi nào bỏ kiểu thường

Sau 5 lần deploy prod liên tiếp bằng `xanh-lam` không có 502, đặt nó làm mặc định và xoá
nhánh `thuong`; không giữ hai đường mãi.
