# STAGING ONLINE — https://staging.dr4women.io.vn

Dựng 01/10/2026 (Tuyền chốt). Bản thử giống prod để mọi người vào kiểm, bấm
"nghịch" thoải mái cho ra lỗi — trước khi một thay đổi lên prod.

## Ai vào, đăng nhập thế nào

- Ai có **tài khoản prod** là vào được, bằng **đúng email + mật khẩu prod**
  (tài khoản nạp nguyên từ bản sao lưu, không đổi mật khẩu). Không có đăng ký mới.
- Đầu mọi trang có dải vàng **"STAGING — bản thử, dữ liệu khách đã che"**.
  Không thấy dải → bạn đang ở PROD.
- Đổi mật khẩu trên staging **không** đổi ở prod, và bị ghi đè lại đêm đó.

## Dữ liệu

- Mỗi đêm **03:30** nạp lại từ bản sao lưu prod 02:15 (`staging-nap-ban-sao.sh`,
  hẹn giờ `clinicai-staging-nap.timer`). Mọi thứ bấm trên staging **mất** sau đêm đó.
- **Giữ nguyên:** nhân sự, tài khoản, phòng, lịch trực, dịch vụ, giá, kho, mã khách
  (BN-…), giới tính, tỉnh/phường, nội dung khám.
- **Đã che (dữ liệu khách):** tên → "Khách 0001" (số ổn định qua các đêm), SĐT →
  09/08/07…xxxxxxxx giả, CCCD giả, ngày sinh lệch ±14 ngày, địa chỉ → "Số n đường
  Thử", người thân, kênh liên lạc, người giới thiệu, ghi chú tự do về khách, nội
  dung CSKH, phản hồi, tin nhắn → "(đã che)". Tên khách nằm trong thông báo / văn
  bản khám / JSON sự kiện được thay bằng tên giả; mọi SĐT, email trong văn bản →
  giả. Danh sách cột đầy đủ: bảng `_che_cot` trong `scripts/staging-che-du-lieu.sql`.
  Nạp + che là **một giao dịch** — dữ liệu chưa che không bao giờ nằm lại staging.
- **Phiên đăng nhập được giữ qua đêm nạp lại (02/10):** `TRUNCATE auth.users CASCADE`
  xoá cả `auth.sessions` / `refresh_tokens`, nên script chép chúng ra bảng tạm trước
  và trả lại (chỉ phiên của tài khoản còn tồn tại) trong cùng giao dịch — sáng ra
  không ai phải đăng nhập lại. Trả lại hỏng thì chỉ in cảnh báo, nạp lại vẫn chạy
  (không giữ được phiên ≠ không có staging). Nếu phiên vẫn mất (đổi mật khẩu, GoTrue
  mất dữ liệu…), ứng dụng tự đưa người dùng về `/login` kèm câu "Phiên đăng nhập đã
  hết — vui lòng đăng nhập lại" thay vì để họ kẹt ở màn cũ (`lib/het-phien.ts`).
- **Không có** ảnh / video / PDF kết quả (không chép kho Viettel) — màn hiện
  "không có tệp" là đúng. Tệp tải lên staging nằm ở `~/clinicai-staging-data`.
- **Không gửi gì ra ngoài:** không khoá Telegram / Zalo / SMS / POS / AI thật
  (`scripts/lib/staging-chung.sh` từ chối chạy nếu thấy).

## Kiến trúc (kiểu `chung` — mặc định, chung VPS `clinic-vps-moi`)

```
khách ─► Caddy PROD (TLS cho cả hai tên miền)
           ├─ dr4women.io.vn          ─► prod (như cũ)
           └─ staging.dr4women.io.vn  ─► [mạng cầu clinicai_staging_edge]
                                           ─► Caddy STAGING (clinicai-staging-cong)
                                                ├─ /auth/v1 ─► Supabase staging
                                                ├─ /rest/v1 /realtime/v1 ─► 403 (đóng 23/11)
                                                └─ còn lại ─► dashboard ─► api ─► Postgres staging
```

| | prod | staging |
|---|---|---|
| Thư mục code | `~/clinicai` (nhánh main) | `~/clinicai-staging` (clone riêng, đứng tách rời) |
| Compose project | `clinicai_prod`, `clinicai_db` | `clinicai_staging`, `clinicai_stg_db` |
| Database | `clinicai_db` | `clinicai_stg_db` (volume riêng) |
| Env | `.env.prod` | `.env.staging` (khoá JWT/DB/API riêng) |
| Ảnh | `:prod` | `:staging` |
| Khoá deploy | `/tmp/clinicai-deploy.lock` | `/tmp/clinicai-staging-deploy.lock` |

Thứ duy nhất dùng chung là **Caddy prod**: nó đọc thêm `caddy/them/staging.caddy`
(tệp không theo git, script viết) và được nối vào mạng cầu. Mạng cầu chỉ có hai
Caddy — không database, không api nào của hai bên.

### Chốt bảo vệ prod (chung máy)

- `mem_limit` từng container: ứng dụng 896m + Supabase 624m = 1520m (Realtime tắt).
  Đo local lúc rảnh: ~370MiB + ~185MiB.
- `oom_score_adj` 800–900: máy hết RAM thì kernel giết staging trước (prod = 0).
- `cpu_shares` 256 (prod 1024). Hẹn giờ nạp chạy `Nice=19`, `IOSchedulingClass=idle`.
- Dựng ảnh bằng builder buildx **riêng** có trần RAM (`STG_BUILDER_RAM`, mặc định
  3g — `next build` đo đỉnh 2,6GiB; trần 1,4G bị giết sau 10 giây) + `cpu-shares`
  128, dựng từng ảnh một; client chạy `nice -n 19 ionice -c3`. (`nice` một mình
  KHÔNG đủ: `docker build` chỉ gửi lệnh, việc dựng chạy trong buildkitd.)
  Trong lúc dựng, ứng dụng staging TẠM TẮT (trả RAM); cần RAM khả dụng ≥ trần
  builder + 768MB chừa cho prod, thiếu thì bật lại bản cũ và dừng.
- Từ chối dựng/deploy khi: RAM khả dụng < 2,5G · đĩa trống < 8G · prod đang
  deploy. Sau mỗi deploy dọn ảnh staging treo + bộ nhớ tạm builder staging.
- Postgres staging nhỏ (`shared_buffers=64MB`, `max_connections=60`) nhưng
  `max_locks_per_transaction=256` — xem sự cố 08/10 dưới đây. Mọi tham số nằm
  ở `command:` của `db` trong `docker-compose.supabase.staging.yml`, **không**
  `ALTER SYSTEM` (nằm trong volume, dựng lại là mất; tham số dòng lệnh cũng
  thắng `postgresql.auto.conf`).
- **Giờ khám — `deploy-staging.sh` dừng, kèm cách đi tiếp (14/10; khung đổi 11/11):
  thứ 2–6 16h–23h, thứ 7 + Chủ nhật 7h–23h (giờ VN).** Ngày thường trước 16h deploy thoải mái.
  Staging chung 4 nhân với prod; đo 14/10 prod ~14 req/giây, CPU dashboard 130% /
  API 60% / DB 110% lúc cao điểm, p95 1,3s. Dựng ảnh trong giờ ấy làm khách thấy
  chậm. Ngoài giờ khám không đổi gì. Cố ý dựng giữa giờ (sửa khẩn, hoặc Tuyền xác
  nhận phòng khám đang vắng) thì đặt biến đứng đầu lệnh — script vẫn dựng, chỉ in
  cảnh báo: `ssh clinic-vps-moi "cd ~/clinicai-staging && CHO_PHEP_GIO_KHAM=1 ./scripts/deploy-staging.sh 301"`.
  Khung giờ nằm ở MỘT chỗ, `scripts/lib/gio-kham.sh`, dùng chung với chặn giờ khám
  của deploy prod (`deploy-backend.sh`); đổi khung = sửa tệp đó bằng PR (không còn
  biến `GIO_KHAM_TU` / `GIO_KHAM_DEN`). Giờ và thứ tính từ UTC+7 (= Asia/Ho_Chi_Minh),
  không phụ thuộc múi giờ của VPS. Chỉ áp kiểu `chung` (máy văn phòng không xét).
  `nice -n 19` + `ionice -c3` (client) và builder buildx `cpu-shares 128` đã có từ
  trước; chúng chỉ nhường lúc tranh chấp, không thay được việc né giờ khám.
- **Bộ nhớ đệm tài nguyên tĩnh (14/10):** Caddy (prod + staging) đặt
  `Cache-Control: public, max-age=86400, stale-while-revalidate=604800` cho
  `/manifest.webmanifest`, `/favicon.ico`, `/icon.png`, `/apple-icon.png`, `/pwa/*`,
  `/logo.png`, `/clinicai-logo.svg` (chỉ khi upstream trả 2xx) — trước đó Next trả
  `max-age=0`, trình duyệt hỏi lại mỗi lần chuyển trang (~28% request). Kiểm sau
  deploy: `curl -sI https://staging.dr4women.io.vn/manifest.webmanifest | grep -i cache-control`
  phải ra đúng MỘT dòng `max-age=86400…`; `curl -sI …/login` vẫn `max-age=0`.
  Đổi icon PWA: đặt tên tệp mới + sửa `app/manifest.ts` (máy khách giữ bản cũ tới ~1 ngày).

### Sự cố 08/10/2026 — nạp lại hỏng "out of shared memory"

`staging-nap-ban-sao.sh` bước 4 nạp + che trong MỘT giao dịch: DROP schema
public (khoá mọi bảng/chỉ mục/toast CŨ) rồi tạo lại ~300 bảng (khoá mọi đối
tượng MỚI), giữ hết tới COMMIT. Đếm 08/10 trên khuôn test 150 bảng: ~840 quan
hệ (533 chỉ mục, 140 toast) → lược đồ prod ~300 bảng cỡ 2.000–2.500 quan hệ,
cũ + mới ≈ 5.000 khoá. Bảng khoá chung chỉ có `max_locks_per_transaction ×
max_connections` = 64 × 60 = 3.840 chỗ → hỏng "out of shared memory … increase
max_locks_per_transaction" (giao dịch rollback, staging giữ dữ liệu đêm trước).
Vá tạm bằng `ALTER SYSTEM` + restart, rồi đưa vào compose: 256 → 15.360 chỗ
(dư ~3 lần, tốn thêm vài MB). Lỗi quay lại thì tăng tiếp ở compose, đừng tách
giao dịch (tách là mất "che xong mới commit"). CI không cần: job database và
`test-nhanh.sh` áp migration từng tệp, mỗi tệp một giao dịch nhỏ.

## Lệnh (gõ từ Mac)

Dựng lần đầu / dựng lại (chạy lại được; đòi prod đã deploy bản có `caddy/them`):

```bash
ssh clinic-vps-moi "git -C ~/clinicai fetch -q origin && git -C ~/clinicai show origin/main:scripts/staging-dung-lan-dau.sh > /tmp/stg-dung.sh && bash /tmp/stg-dung.sh"
```

Đưa một PR / nhánh lên staging (mặc định main):

```bash
ssh clinic-vps-moi "cd ~/clinicai-staging && ./scripts/deploy-staging.sh 301"
ssh clinic-vps-moi "cd ~/clinicai-staging && ./scripts/deploy-staging.sh claude/ten-nhanh"
```

Nhánh có migration mới: deploy xong chạy thêm (database STAGING):

```bash
ssh clinic-vps-moi "cd ~/clinicai-staging && CLINIC_DB_CONTAINER=clinicai_stg_db ./scripts/apply-pending-migrations.sh --apply"
```

Nạp lại dữ liệu ngay (không chờ đêm):

```bash
ssh clinic-vps-moi "cd ~/clinicai-staging && ./scripts/staging-nap-ban-sao.sh"
```

Xem lần nạp / deploy gần nhất:

```bash
ssh clinic-vps-moi "tail -5 ~/.local/state/clinicai-staging-nap.log ~/.local/state/clinicai-staging-deploy.log; systemctl list-timers clinicai-staging-nap.timer --no-pager"
```

### Tắt staging

Tạm dừng (giữ dữ liệu, bật lại bằng `up -d` hoặc `deploy-staging.sh`):

```bash
ssh clinic-vps-moi "cd ~/clinicai-staging && sudo systemctl disable --now clinicai-staging-nap.timer && CLINIC_ENV_FILE=.env.staging docker compose --env-file .env.staging -f docker-compose.yml -f docker-compose.staging.yml -p clinicai_staging stop && docker compose --env-file .env.staging -f docker-compose.supabase.yml -f docker-compose.supabase.staging.yml -p clinicai_stg_db stop"
```

Gỡ hẳn site khỏi Caddy prod (khởi động lại Caddy prod ~1–2 giây):

```bash
ssh clinic-vps-moi "rm ~/clinicai/caddy/them/staging.caddy && docker exec clinicai_prod-caddy-1 caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile && docker restart clinicai_prod-caddy-1"
```

### Hẹn giờ (khi không có sudo không mật khẩu)

`staging-dung-lan-dau.sh` tự cài nếu `sudo -n` được. Không thì chép tay
`scripts/systemd/clinicai-staging-nap.{service,timer}` vào `/etc/systemd/system/`
(thay `@STAGING_DIR@`, `@USER@`, `@STAGING_KIEU@`), rồi
`sudo systemctl daemon-reload && sudo systemctl enable --now clinicai-staging-nap.timer`.

## Máy văn phòng (kiểu `van-phong`)

Staging chạy trên một máy Ubuntu riêng ở văn phòng, **địa chỉ và tài khoản giữ nguyên**:

```
khách ─► staging.dr4women.io.vn ─► Caddy PROD (VPS, giữ TLS) ─► WireGuard ─► Caddy STAGING (máy văn phòng)
máy văn phòng ─► VPS: kéo bản sao lưu đêm bằng khoá SSH chỉ-đọc
```

- Máy văn phòng gọi ra VPS nên router không phải mở cổng, không cần IP tĩnh.
- VPS chỉ gọi được cổng web staging (8080). Máy văn phòng không mở được kết nối nào
  vào container của prod. Luật chặn nằm trong `wg0.conf` do `noi-wireguard-staging.sh`
  viết; phép thử thật: `scripts/tests/thu-may-van-phong.sh`.
- Máy tắt hoặc mất mạng → staging báo 502, prod không ảnh hưởng.
- Bản sao lưu kéo về là dữ liệu CHƯA CHE: nằm trong thư mục riêng (700) lúc nạp và bị
  xoá khi script thoát, kể cả khi hỏng. Ổ đĩa của máy nên mã hoá.

### Dựng

Máy: x86-64, RAM ≥ 8 GB (nên 16), trống ≥ 100 GB, Ubuntu LTS, dây mạng. Cài Docker Engine
theo https://docs.docker.com/engine/install/ubuntu/ (kèm buildx, compose), `git`, `rsync`,
`python3`; đặt múi giờ (hẹn giờ 03:30 tính theo giờ máy):

```bash
sudo timedatectl set-timezone Asia/Ho_Chi_Minh
```

1. **Nối WireGuard** — `scripts/noi-wireguard-staging.sh`, ba bước ghi ở đầu tệp: `khoa`
   trên cả hai máy → `vps <khoá máy văn phòng>` trên VPS → `van-phong <khoá VPS> <địa
   chỉ VPS>` ở máy văn phòng. Khoá in ra là khoá công khai; khoá riêng không rời máy.
2. **Khoá kéo bản sao lưu.** Ở máy văn phòng tạo khoá SSH riêng, đặt bí danh
   `vps-sao-luu` trong `~/.ssh/config` (HostName `10.77.0.1`, User `clinicai`,
   IdentityFile khoá đó). Trên VPS thêm vào `~/.ssh/authorized_keys` MỘT dòng:
   `from="10.77.0.2",restrict,command="rrsync -ro /home/clinicai/backups/clinicai" <khoá công khai>`.
   Kiểm: `rsync --list-only vps-sao-luu:/` ra danh sách, `ssh vps-sao-luu ls` bị từ chối.
3. **Dựng.** Clone repo vào `~/clinicai-staging`, rồi:

   ```bash
   cd ~/clinicai-staging && STAGING_KIEU=van-phong STAGING_DIA_CHI_NOI=10.77.0.2 BAN_SAO_SSH=vps-sao-luu bash scripts/staging-dung-lan-dau.sh
   ```

   Máy này không có `.env.prod`, nên hai cờ nghiệp vụ `MO_QUYEN_TAM_THOI` và
   `KET_QUA_VIDEO_UPLOAD_ENABLED` phải đặt đứng đầu lệnh nếu prod đang bật. Lần sau mọi
   lệnh đọc kiểu máy từ `.env.staging`, không phải nhắc lại.

### Chuyển tên miền sang, và quay về

Chỉ chuyển khi: hai đêm nạp liền không lỗi · đúng bản code đang ở staging cũ · 0 tên và
0 SĐT khách thật · tắt/bật máy thì staging tự lên lại · đăng nhập được, có dải vàng.
Bấm thử trước khi chuyển: mở `http://10.77.0.2:8080` bằng trình duyệt trên chính máy
văn phòng (máy khác trong văn phòng không vào được địa chỉ này).

```bash
ssh clinic-vps-moi "cd ~/clinicai-staging && ./scripts/staging-chuyen-may.sh van-phong"
```

```bash
ssh clinic-vps-moi "cd ~/clinicai-staging && ./scripts/staging-chuyen-may.sh vps"
```

Script từ chối trong giờ khám hoặc khi prod đang deploy, và tự trả lại đích cũ nếu prod
hay staging không mở được. Sau khi chuyển: **dừng** staging cũ trên VPS (mục "Tắt
staging", lệnh tạm dừng) nhưng giữ dữ liệu ít nhất 7 ngày làm đường lùi; lùi thì bật nó
lên trước rồi mới chạy lệnh `vps`.

**Drive kết quả đối tác** (`GOOGLE_DRIVE_SA_KEY_FILE`): để trống ở máy mới tới khi staging
cũ đã dừng — hai bản cùng đọc một thư mục thử là giành tệp của nhau.

Các lệnh ở mục "Lệnh" phía trên chạy nguyên trên máy văn phòng, chỉ khác máy để ssh vào.

## Rủi ro — đọc trước khi mở cho nhiều người

1. **Chung máy với prod.** Đã có trần RAM/CPU + giết-trước; vẫn là cùng đĩa,
   cùng mạng ra ngoài. Deploy staging lúc đông khách: tránh (dựng ảnh ăn CPU vài
   phút dù đã hạ ưu tiên).
2. **Lộ staging = lộ BĂM mật khẩu prod** (bcrypt, `auth.users`). Bcrypt chậm bẻ
   nhưng mật khẩu yếu vẫn rơi. Vì vậy: không đăng ký công khai (GoTrue tắt
   signup), chỉ người có tài khoản prod; giới hạn dò mật khẩu `auth-guard` như
   prod; khoá JWT riêng (token staging không dùng được ở prod và ngược lại).
3. **Che dữ liệu không tuyệt đối:** tên khách viết kiểu khác (chỉ tên gọi, viết
   tắt) trong văn bản khám có thể sót — ghi chú tự do vì vậy bị thay hẳn. Cột
   định danh mới ở migration sau → test `test_staging_che_du_lieu.py` đỏ cho tới
   khi được xếp loại.
4. **Sổ migration:** lấy từ manifest của chính bản sao lưu (`backup-db.sh` ghi dòng
   `migrations=`). Bản sao cũ chưa có dòng đó: kiểu `chung` đọc database prod, máy văn
   phòng đoán theo nhánh main (sai nếu prod đi trước main). Migration áp lên prod SAU
   02:15 thì staging thiếu nó tới đêm sau.
5. **Rollback deploy prod** chạy compose từ bản sao `git archive` (không có
   `caddy/them/staging.caddy`) → site staging mất tới lần deploy prod sau, hoặc
   chạy lại lệnh dựng lần đầu.
