#!/bin/bash
# THỬ THẬT deploy xanh-lam trên máy dev: Docker thật, Caddy thật, ĐÚNG
# scripts/deploy-backend.sh + docker-compose.yml + Caddyfile của repo; chỉ api /
# dashboard là máy chủ giả. Trong lúc deploy có người "bấm" liên tục và những
# request 6 giây đang dở — đếm xem bao nhiêu lượt hỏng.
#
#   ./scripts/tests/thu-xanh-lam.sh          # ~10 phút, chạy hết 9 ca
#
# Không nằm trong CI (cần Docker, lâu). CI canh logic bằng src/tests/test_deploy_xanh_lam.py.
# Dùng tên project `clinicai_staging` trên MÁY DEV; đã có container tên đó thì từ chối.
set -euo pipefail

GOC="$(cd "$(dirname "$0")/../.." && pwd)"
CONG="${CONG:-18080}"
PROJECT=clinicai_staging
MANG=thu_xanh_lam_sb

if [ -n "$(docker ps -aq --filter "label=com.docker.compose.project=$PROJECT")" ] || \
   docker image inspect clinicai-api:staging >/dev/null 2>&1; then
  echo "!! máy này đang có staging thật ($PROJECT / clinicai-api:staging) — không thử ở đây." >&2
  exit 1
fi

# Dưới $HOME: Colima chỉ gắn thư mục nhà vào máy ảo.
mkdir -p "$HOME/.cache"
NOI="$(mktemp -d "$HOME/.cache/thu-xanh-lam.XXXXXX")"
REPO="$NOI/repo"
PIDS=""
don() {
  # shellcheck disable=SC2086
  [ -z "$PIDS" ] || kill $PIDS 2>/dev/null || true
  # shellcheck disable=SC2046
  docker rm -f $(docker ps -aq --filter "label=com.docker.compose.project=$PROJECT") >/dev/null 2>&1 || true
  # shellcheck disable=SC2046
  docker volume rm $(docker volume ls -q --filter "label=com.docker.compose.project=$PROJECT") >/dev/null 2>&1 || true
  # shellcheck disable=SC2046
  docker network rm $(docker network ls -q --filter "label=com.docker.compose.project=$PROJECT") "$MANG" >/dev/null 2>&1 || true
  docker image rm clinicai-{api,dashboard}:staging{,-truoc} >/dev/null 2>&1 || true
  rm -rf "$NOI"
}
trap don EXIT

mkdir -p "$REPO/scripts/lib" "$REPO/src/dashboard" "$REPO/caddy/them" "$REPO/monitoring"
cp "$GOC/scripts/deploy-backend.sh" "$REPO/scripts/"
cp "$GOC"/scripts/lib/{gio-kham,prod-chan-de,xanh-lam}.sh "$REPO/scripts/lib/"
cp -R "$GOC/docker" "$REPO/docker"
cp "$GOC/.gitignore" "$GOC/docker-compose.xanh-lam.yml" "$REPO/"
cp "$GOC/caddy/them/README.md" "$REPO/caddy/them/"
# Tên miền giám sát thật → tên giả: Caddy thử KHÔNG được đi xin chứng chỉ thật.
sed 's#{$GIAMSAT_ADDRESS:giamsat.dr4women.io.vn}#http://giamsat.localhost#' \
  "$GOC/caddy/Caddyfile" > "$REPO/caddy/Caddyfile"
if grep -v '^[[:space:]]*#' "$REPO/caddy/Caddyfile" | grep -q 'dr4women'; then
  echo "!! Caddyfile thử còn tên miền thật" >&2; exit 1
fi
# Công cụ theo dõi không liên quan: thay ảnh cho nhẹ.
sed -E 's#image: (louislam|amir20)/.*#image: caddy:2-alpine#' "$GOC/docker-compose.yml" > "$REPO/docker-compose.yml"

cat > "$REPO/gia.py" <<'PY'
"""api / dashboard / worker giả. BAN = nội dung bản; `hong*` = bản hỏng cố ý."""
import os, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BAN = open("/ban").read().strip()
if "clinicai.worker" in sys.argv:
    while True:
        open("/tmp/worker-alive", "w").write(str(int(time.time())))
        time.sleep(5)
CHINH = os.environ.get("CLINIC_API_URL", "") == "http://api:8000"
HONG = BAN.startswith("hong-moi") or (BAN.startswith("hong-chinh") and CHINH)


# hong-sau: bản tạm qua hết phép thử, nhận khách rồi mới hỏng; /health vẫn xanh.
HONG_SAU = BAN.startswith("hong-sau") and not CHINH
so_login = 0


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        global so_login
        if self.path == "/login" and HONG_SAU:
            so_login += 1
            if so_login > 100:
                self.send_response(500)
                self.end_headers()
                return
        if self.path.startswith("/health") and HONG:
            self.send_response(500)
            self.end_headers()
            return
        if self.path == "/cham":
            time.sleep(6)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(BAN.encode())

    def log_message(self, *a):
        pass


ThreadingHTTPServer(("0.0.0.0", int(sys.argv[1])), H).serve_forever()
PY
dockerfile() {
  cat <<EOF
FROM alpine:latest
RUN apk add --no-cache python3 curl && ln -sf /usr/bin/python3 /usr/local/bin/python && mkdir -p /m/clinicai
COPY gia.py /gia.py
COPY ban /ban
RUN printf 'import sys; sys.argv=["x","clinicai.worker"]; exec(open("/gia.py").read())' > /m/clinicai/worker.py
ENV PYTHONPATH=/m
CMD ["python3", "/gia.py", "$1"]
EOF
}
dockerfile 8000 > "$REPO/Dockerfile.api"
dockerfile 3000 > "$REPO/src/dashboard/Dockerfile.dashboard"
cp "$REPO/gia.py" "$REPO/src/dashboard/gia.py"

cat > "$NOI/.env.staging" <<EOF
APP_ENV=staging
COMPOSE_PROJECT_NAME=$PROJECT
IMAGE_TAG=staging
COMPOSE_PROFILES=
SITE_ADDRESS=:80
CADDY_BIND_ADDRESS=127.0.0.1
CADDY_HTTP_PORT=$CONG
CADDY_HTTPS_PORT=$((CONG + 1))
KUMA_PORT=$((CONG + 2))
DOZZLE_PORT=$((CONG + 3))
SUPABASE_NETWORK=$MANG
SUPABASE_URL=http://gia:8000
SUPABASE_ANON_KEY=gia
SUPABASE_SERVICE_ROLE_KEY=gia
DATABASE_URL=postgresql://gia:gia@gia:5432/gia
BACKEND_API_KEY=gia
EOF
# Script deploy dọn bộ nhớ tạm của Docker sau khi xong: đúng trên VPS, nhưng ở đây là
# bộ nhớ tạm của MÁY DEV — chặn riêng lệnh ấy, mọi lệnh khác đi thẳng.
THAT="$(command -v docker)"
mkdir "$NOI/bin"
printf '#!/bin/bash\n[ "$1 ${2:-}" != "builder prune" ] || exit 0\nexec "%s" "$@"\n' "$THAT" > "$NOI/bin/docker"
chmod +x "$NOI/bin/docker"

docker network create "$MANG" >/dev/null
git -C "$REPO" init -q

N=0
deploy() { # deploy <kiểu> <tên bản> — chạy đúng script deploy, trả mã thoát
  N=$((N + 1))
  printf '%s\n' "$2" | tee "$REPO/ban" > "$REPO/src/dashboard/ban"
  git -C "$REPO" add -A
  git -C "$REPO" -c user.name=Thu -c user.email=thu@example.test commit -qm "$2"
  git -C "$REPO" tag "staging-thu-$N"
  ( cd "$REPO" && DEPLOY_KIEU="$1" CLINIC_PATH_PREFIX="$NOI/bin" CLINIC_ENV_DIR="$NOI" CLINIC_DEPLOY_LOCK="$NOI/khoa" \
      DEPLOY_SOURCE_REF="staging-thu-$N" XL_NGAM_GIAY="${NGAM:-10}" XL_THAO_GIAY=8 XL_CHO_LAN=12 \
      exec sh -c 'echo $$ > "$CLINIC_ENV_DIR/pid"; exec ./scripts/deploy-backend.sh staging' ) > "$NOI/deploy-$N.log" 2>&1
}

bam() { # 3 người bấm liên tục + request 6 giây gối nhau. Mỗi người một tệp ghi.
  local i
  rm -f "$NOI"/bam.* "$NOI"/cham.* "$NOI/thoi"; PIDS=""
  for i in 1 2 3; do
    ( while [ ! -e "$NOI/thoi" ]; do
        ma=$(curl -s -m 10 -H Host:thu.test -o /dev/null -w '%{http_code}' "http://127.0.0.1:$CONG/login" || true)
        echo "$ma" >> "$NOI/bam.$i"; sleep 0.05
      done ) & PIDS="$PIDS $!"
    ( sleep "$i"; while [ ! -e "$NOI/thoi" ]; do
        ma=$(curl -s -m 20 -H Host:thu.test -o /dev/null -w '%{http_code}' "http://127.0.0.1:$CONG/cham" || true)
        echo "$ma" >> "$NOI/cham.$i"
      done ) & PIDS="$PIDS $!"
  done
}
thoi_bam() { # để request đang dở chạy nốt rồi mới đếm
  touch "$NOI/thoi"
  # shellcheck disable=SC2086
  wait $PIDS 2>/dev/null || true
  PIDS=""
  cat "$NOI"/bam.? > "$NOI/bam.log"; cat "$NOI"/cham.? > "$NOI/cham.log"
}

cua() { docker ps -q --filter "label=com.docker.compose.project=$PROJECT" --filter "label=com.docker.compose.service=$1"; }

# Deploy bị giết hẳn (máy tắt, kill -9) đúng lúc khách đang ở bản tạm. Khoá deploy còn
# nằm lại: người vận hành phải tự xoá, như ngoài đời.
giet_giua_chung() {
  NGAM=60 deploy xanh-lam "$1" & local pid=$!
  while ! grep -q 'theo dõi' "$NOI/deploy-$((N + 1)).log" 2>/dev/null; do sleep 0.5; done
  kill -KILL "$(cat "$NOI/pid")"
  wait "$pid" 2>/dev/null || true
  N=$((N + 1))
  rmdir "$NOI/khoa"
  [ "$(curl -s -m 5 -H Host:thu.test "http://127.0.0.1:$CONG/login")" = "$1" ] || {
    DO=1; echo "!! dựng cảnh hỏng: khách không ở bản tạm $1"; }
}

DO=0
ca() { # ca <mô tả> <kiểu> <bản> <mã thoát mong: 0|khac0> <bản phải đang chạy> <hỏng: khong|co|chap>
  local ma=0 tong hong cham_hong dang dung="" truoc=$SECONDS
  bam
  if [ -n "${DUNG_SAU:-}" ]; then
    deploy "$2" "$3" & local pid=$!
    while ! grep -q 'theo dõi' "$NOI/deploy-$((N + 1)).log" 2>/dev/null; do sleep 0.5; done
    sleep 2
    # Mất cổng đổi cấu hình đúng lúc phải quay về → buộc đi đường khởi động lại Caddy.
    [ -z "${MAT_CONG:-}" ] || docker exec "$(cua caddy)" rm -f /run/caddy-admin.sock
    kill -TERM "$(cat "$NOI/pid")" || true
    wait "$pid" || ma=$?
    N=$((N + 1))
  else
    deploy "$2" "$3" || ma=$?
  fi
  sleep 1
  thoi_bam
  tong=$(wc -l < "$NOI/bam.log" | tr -d ' ')
  hong=$(grep -cv '^200$' "$NOI/bam.log" || true)
  cham_hong=$(grep -cv '^200$' "$NOI/cham.log" || true)
  dang="$(curl -s -m 5 -H Host:thu.test "http://127.0.0.1:$CONG/login")"
  if [ "$4" = 0 ]; then [ "$ma" = 0 ] || dung="$dung [mã thoát $ma]"; else [ "$ma" != 0 ] || dung="$dung [đáng lẽ phải báo lỗi]"; fi
  [ "$dang" = "$5" ] || dung="$dung [đang chạy '$dang', mong '$5']"
  # Ảnh mang thẻ :staging phải là bản đang chạy — không thì lần `up` sau dựng nhầm.
  [ "$(docker run --rm clinicai-dashboard:staging cat /ban)" = "$5" ] || dung="$dung [thẻ ảnh lệch]"
  [ -z "$(docker ps -aq --filter "label=com.docker.compose.service=dashboard-moi")" ] || dung="$dung [còn bản tạm]"
  case "$6" in
    khong) [ "$hong$cham_hong" = 00 ] || dung="$dung [có lượt lỗi]" ;;
    co)    [ "$hong" -gt 0 ] || dung="$dung [phép đo không thấy gián đoạn]" ;;
    chap)  ;; # Caddy khởi động lại, hoặc bản tạm hỏng khi có khách: vài lượt lỗi là đúng
  esac
  if [ -z "$dung" ]; then dung=ĐẠT; else
    DO=1; dung="HỎNG$dung"; echo "--- deploy-$N.log"; tail -30 "$NOI/deploy-$N.log"
    echo "--- mã trả về: bấm / 6 giây"; sort "$NOI/bam.log" | uniq -c; sort "$NOI/cham.log" | uniq -c
  fi
  printf '%-44s %s · %s lượt bấm, lỗi %s · request 6s lỗi %s · %ss\n' "$1" "$dung" "$tong" "$hong" "$cham_hong" "$((SECONDS - truoc))"
}

echo "== dựng bản đầu tiên (v1) =="
deploy thuong v1 || { cat "$NOI/deploy-1.log"; exit 1; }
# Phép đo phải thông TRƯỚC khi đo: không thì mọi ca "lỗi 100%" vì chính bộ thử.
[ "$(curl -s -m 5 -H Host:thu.test "http://127.0.0.1:$CONG/login")" = v1 ] || {
  echo "!! từ máy này không bấm được vào Caddy thử:"; curl -s -H Host:thu.test -v -m 5 "http://127.0.0.1:$CONG/login" 2>&1 | tail -15
  docker ps --filter "label=com.docker.compose.project=$PROJECT"; exit 1; }
[ -z "${CHI_DUNG:-}" ] || exit 0
ca "xanh-lam, bản tốt"                         xanh-lam v2           0    v2 khong
ca "xanh-lam, bản mới không khoẻ"              xanh-lam hong-moi     khac0 v2 khong
NGAM=30 DUNG_SAU=1 ca "xanh-lam, người bấm dừng khi theo dõi" xanh-lam v3 khac0 v2 khong
NGAM=60 ca "xanh-lam, bản tạm hỏng khi đã có khách" xanh-lam hong-sau  khac0 v2 chap
ca "xanh-lam, bản chính hỏng sau khi chuyển"  xanh-lam hong-chinh   khac0 v2 khong
NGAM=30 DUNG_SAU=1 MAT_CONG=1 ca "xanh-lam, quay về khi Caddy mất cổng đổi" xanh-lam v3 khac0 v2 chap
giet_giua_chung bo-do
ca "xanh-lam sau khi lần trước bị giết, bản hỏng" xanh-lam hong-moi  khac0 v2 khong
giet_giua_chung bo-do-2
ca "xanh-lam sau khi lần trước bị giết, bản tốt" xanh-lam v5         0    v5 khong
ca "đối chứng: kiểu thường phải thấy gián đoạn" thuong  v4           0    v4 co
[ "$DO" = 0 ] && echo "== TẤT CẢ ĐẠT ==" || { echo "== CÓ CA HỎNG =="; exit 1; }
