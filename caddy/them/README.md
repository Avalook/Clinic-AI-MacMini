# caddy/them — site PHỤ cho Caddy của prod

Caddy prod đọc mọi `*.caddy` trong thư mục này (`import /etc/caddy/them/*.caddy`
ở cuối `caddy/Caddyfile`). Không có tệp nào thì không có gì thêm — prod như cũ.

Tệp `*.caddy` ở đây KHÔNG vào git (`.gitignore`): chúng do script trên máy chủ
viết ra. `staging.caddy` chỉ có MỘT chỗ viết: `scripts/lib/staging-site.sh`, từ mẫu
`caddy/staging-tren-prod.caddy.mau`. Không vào git nên cây prod vẫn sạch và
`deploy-backend.sh` không từ chối deploy.

Đừng sửa tay `staging.caddy`: đổi staging giữa VPS và máy văn phòng bằng
`scripts/staging-chuyen-may.sh` (kiểm, nạp lại Caddy, hỏng thì tự trả lại).

Lưu ý: deploy prod mà phải ROLLBACK thì compose chạy từ thư mục bản cũ (bản sao
`git archive`, không có tệp ở đây) → site phụ mất tới lần deploy prod sau, hoặc
chạy lại `scripts/staging-dung-lan-dau.sh`.
