#!/usr/bin/env bash
# THỬ THẬT đường nối VPS ↔ máy văn phòng, bằng hai container đóng vai hai máy.
# Chạy tay trên Mac (cần Docker, ~2 phút, tải gói Ubuntu); CI không chạy.
#
#   ./scripts/tests/thu-may-van-phong.sh
#
# Dùng CHÍNH scripts/noi-wireguard-staging.sh và scripts/staging-nap-ban-sao.sh.
# Đo:
#   1. VPS gọi được web staging (cổng Docker "publish", tức DNAT) qua WireGuard
#   2. VPS KHÔNG gọi được SSH, cổng khác, hay container khác của máy văn phòng
#   3. Máy văn phòng KHÔNG gọi được container nào trong VPS, kể cả khi ai đó có
#      quyền root ở đó tự sửa AllowedIPs để thử
#   4. Khoá SSH `rrsync -ro`: kéo được bản sao lưu, không chạy lệnh, không ghi
#   5. Script nạp chọn đúng bản, và bản chưa che biến mất sau khi chạy
#
# Không đụng VPS thật, không dùng dữ liệu thật; container và mạng thử tự xoá.

set -euo pipefail
GOC="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
MANG=thu_vp_internet VPS=thu_vp_vps VP=thu_vp_may
DAT=0 HONG=0

don() { docker rm -f "$VPS" "$VP" >/dev/null 2>&1 || true; docker network rm "$MANG" >/dev/null 2>&1 || true; }
trap don EXIT
don
dat() { DAT=$((DAT + 1)); printf '\033[32m  ĐẠT   %s\033[0m\n' "$*"; }
hong() { HONG=$((HONG + 1)); printf '\033[31m  HỎNG  %s\033[0m\n' "$*"; }
vps() { docker exec -i "$VPS" "$@"; }
vp() { docker exec -i "$VP" "$@"; }
# duoc|chan <câu mô tả> <máy> <lệnh…>
duoc() { local m="$1"; shift; if "$@" >/dev/null 2>&1; then dat "$m"; else hong "$m"; fi; }
chan() { local m="$1"; shift; if "$@" >/dev/null 2>&1; then hong "$m"; else dat "$m"; fi; }

echo "==> Dựng hai máy"
docker network create "$MANG" >/dev/null
for may in "$VPS" "$VP"; do
    docker run -d --name "$may" --network "$MANG" --privileged \
        -v "$GOC:/repo:ro" ubuntu:24.04 sleep infinity >/dev/null
    docker exec "$may" bash -c 'export DEBIAN_FRONTEND=noninteractive; apt-get update -qq &&
        apt-get install -y -qq wireguard-tools iptables iproute2 curl python3 rsync openssh-server >/dev/null 2>&1
        echo 1 > /proc/sys/net/ipv4/ip_forward 2>/dev/null; mkdir -p /run/sshd; ssh-keygen -A >/dev/null; /usr/sbin/sshd'
done

# "Container" trong mỗi máy = một không gian mạng riêng sau cầu, có web ở 80 và một
# cổng không mở ra ngoài ở 5432, ra Internet bằng MASQUERADE — như Docker làm.
gia_container() { # máy, dải
    docker exec "$1" bash -c "
        ip netns add ct && ip link add v0 type veth peer name v1 && ip link set v1 netns ct
        ip addr add $2.1/24 dev v0 && ip link set v0 up
        ip netns exec ct ip addr add $2.2/24 dev v1 && ip netns exec ct ip link set v1 up
        ip netns exec ct ip link set lo up && ip netns exec ct ip route add default via $2.1
        iptables -t nat -A POSTROUTING -s $2.0/24 ! -o v0 -j MASQUERADE
        mkdir -p /web && echo '$1' > /web/login"
    docker exec -d "$1" ip netns exec ct python3 -m http.server 80 -d /web
    docker exec -d "$1" ip netns exec ct python3 -m http.server 5432 -d /web
}
gia_container "$VPS" 172.30.1
gia_container "$VP" 172.30.2

echo "==> Nối WireGuard bằng chính script của repo"
N=/repo/scripts/noi-wireguard-staging.sh
KHOA_VPS="$(vps "$N" khoa | tail -1)"
KHOA_VP="$(vp "$N" khoa | tail -1)"
IP_VPS_THAT="$(docker inspect -f "{{(index .NetworkSettings.Networks \"$MANG\").IPAddress}}" "$VPS")"
vps env WG_CHI_GHI=1 "$N" vps "$KHOA_VP" >/dev/null
vp env WG_CHI_GHI=1 "$N" van-phong "$KHOA_VPS" "$IP_VPS_THAT" >/dev/null
# Cổng "publish" của Docker: chỉ đúng địa chỉ WireGuard, dẫn vào container web.
vp iptables -t nat -A PREROUTING -d 10.77.0.2 -p tcp --dport 8080 -j DNAT --to 172.30.2.2:80
vps wg-quick up wg0 >/dev/null 2>&1 || hong "WireGuard ở VPS không lên"
vp wg-quick up wg0 >/dev/null 2>&1 || hong "WireGuard ở máy văn phòng không lên"
vp python3 - <<'E' >/dev/null 2>&1 || true
import socket; socket.create_connection(("10.77.0.1", 22), 5)
E

echo "==> Ai gọi được gì"
C="curl -fsS -m 4 -o /dev/null"
CT="ip netns exec ct"
duoc "VPS gọi được web staging" vps $C http://10.77.0.2:8080/login
duoc "container Caddy trong VPS gọi được web staging" vps $CT $C http://10.77.0.2:8080/login
chan "VPS không SSH được vào máy văn phòng" vps timeout 4 bash -c 'exec 3<>/dev/tcp/10.77.0.2/22'
vps wg set wg0 peer "$KHOA_VP" allowed-ips 10.77.0.2/32,172.30.2.0/24
vps ip route add 172.30.2.0/24 dev wg0
chan "VPS không vào thẳng được container khác của máy văn phòng" vps $C http://172.30.2.2:5432/login
duoc "đối chứng: gỡ luật chặn ở máy văn phòng thì vào được cả hai" bash -c "
    docker exec $VP bash -c 'iptables-save -t mangle > /luat; iptables -t mangle -F'
    docker exec $VPS timeout 4 bash -c 'exec 3<>/dev/tcp/10.77.0.2/22' &&
    docker exec $VPS $C http://172.30.2.2:5432/login; ma=\$?
    docker exec $VP iptables-restore /luat; exit \$ma"
# Người có quyền root ở máy văn phòng tự mở đường vào container của VPS:
vp wg set wg0 peer "$KHOA_VPS" allowed-ips 10.77.0.1/32,172.30.1.0/24
vp ip route add 172.30.1.0/24 dev wg0
chan "máy văn phòng không gọi được database/API trong VPS" vp $C http://172.30.1.2:5432/login
chan "máy văn phòng không gọi được web nội bộ trong VPS" vp $C http://172.30.1.2:80/login
duoc "đối chứng: gỡ luật chặn thì gọi được (phép thử có đo thật)" bash -c "
    docker exec $VPS iptables -t mangle -F FORWARD
    docker exec $VP $C http://172.30.1.2:5432/login"

echo "==> Kéo bản sao lưu bằng khoá chỉ đọc"
vps bash -c 'mkdir -p /sao-luu && cd /sao-luu
    tao() { t=clinicai_production_clinicai-db_$1
        echo "-- $1" | gzip > $t.sql.gz; echo "-- auth $1" | gzip > ${t}_auth.sql.gz
        { echo "archive_sha256=$(sha256sum < $t.sql.gz | cut -d" " -f1)"
          echo "auth_sha256=$(sha256sum < ${t}_auth.sql.gz | cut -d" " -f1)"
          echo migration_count=60; echo "migrations=$(seq -s, 20261201000001 20261201000060)"; } > $t.sql.gz.manifest; }
    tao 20261224_021501; tao 20261225_021501
    echo dang-ghi-do | gzip > clinicai_production_clinicai-db_20261225_033001.sql.gz
    mkdir -p -m 700 /root/.ssh'
vp bash -c 'mkdir -p -m 700 /root/.ssh; ssh-keygen -q -t ed25519 -N "" -f /root/.ssh/sao-luu
    printf "Host vps-sao-luu\n HostName 10.77.0.1\n IdentityFile /root/.ssh/sao-luu\n StrictHostKeyChecking accept-new\n" > /root/.ssh/config'
KEY="$(vp cat /root/.ssh/sao-luu.pub)"
echo "from=\"10.77.0.2\",restrict,command=\"rrsync -ro /sao-luu\" $KEY" | vps tee /root/.ssh/authorized_keys >/dev/null
duoc "khoá đọc được danh sách bản sao lưu" vp rsync --list-only vps-sao-luu:/
chan "khoá không chạy được lệnh" vp ssh -o BatchMode=yes vps-sao-luu ls /
chan "khoá không ghi được vào kho sao lưu" vp rsync /etc/hostname vps-sao-luu:/
chan "khoá không ra khỏi thư mục sao lưu" vp rsync vps-sao-luu:/../etc/passwd /tmp/lay-trom

echo "==> Chạy script nạp thật (docker giả nhận SQL)"
vp bash -s <<'E'
set -e
mkdir -p /stg/scripts /stg/supabase/migrations /gia
cp -r /repo/scripts/lib /stg/scripts/; cp /repo/scripts/staging-nap-ban-sao.sh /repo/scripts/staging-che-du-lieu.sql /stg/scripts/
for m in 20261019100000_harden_public_function_acl 20261019120000_restrict_stock_postgrest_reads; do echo 'SELECT 1;' > /stg/supabase/migrations/$m.sql; done
printf '#!/bin/sh\nexit 0\n' > /stg/scripts/apply-pending-migrations.sh; chmod +x /stg/scripts/*.sh
cat > /gia/docker <<'D'
#!/bin/bash
case "$*" in
  "inspect clinicai_db") exit 1 ;;
  "inspect -f"*compose.project*) echo clinicai_stg_db ;;
  "inspect -f"*Networks*) echo "clinicai_stg_db_supabase " ;;
  exec*to_regclass*) echo t ;;
  exec*"FROM patient"*) echo "5 0 0 3 2 1" ;;
  exec*single-transaction*) stat -c '%a %n' "$HOME"/.local/state/clinicai-ban-sao-chua-che{,/*} > /luc-nap.txt; cat > /nap.sql ;;
  "exec -i"*) case "$*" in *" -c "*|*-tAc*) ;; *) cat > /dev/null ;; esac ;;
esac
exit 0
D
chmod +x /gia/docker
cat > /stg/.env.staging <<'V'
STAGING_KIEU=van-phong
BAN_SAO_SSH=vps-sao-luu
CADDY_BIND_ADDRESS=10.77.0.2
APP_ENV=staging
COMPOSE_PROJECT_NAME=clinicai_staging
IMAGE_TAG=staging
SUPABASE_PREFIX=clinicai_stg
SUPABASE_NETWORK=clinicai_stg_db_supabase
SUPABASE_GATEWAY_HOST=clinicai_stg_supabase_gateway
AUTH_GUARD_HOST=clinicai_stg_auth_guard
SUPABASE_DB_PORT=54332
SUPABASE_API_PORT=54331
SUPABASE_JWT_SECRET=gia
SUPABASE_DB_PASSWORD=gia
BACKEND_API_KEY=gia
SUPABASE_ANON_KEY=gia
SUPABASE_SERVICE_ROLE_KEY=gia
DATABASE_URL=postgresql+asyncpg://postgres:x@clinicai_stg_db:5432/postgres
V
E
if vp env PATH=/gia:/usr/bin:/bin:/usr/sbin /stg/scripts/staging-nap-ban-sao.sh > /tmp/thu-vp-nap.log 2>&1; then
    dat "script nạp chạy hết"
else
    hong "script nạp dừng"; tail -15 /tmp/thu-vp-nap.log
fi
rm -f /tmp/thu-vp-nap.log
duoc "chọn bản mới nhất ĐỦ BỘ, bỏ bản đang ghi dở" vp grep -q -- '-- 20261225_021501' /nap.sql
duoc "sổ migration lấy từ bản sao (60 dòng)" vp bash -c '[ "$(grep -c "INSERT INTO supabase_migrations" /nap.sql)" = 60 ]'
duoc "lúc nạp: thư mục 700, tệp 600" vp bash -c '[ "$(cut -d" " -f1 /luc-nap.txt | tr "\n" " ")" = "700 600 600 600 " ]'
chan "bản chưa che không còn trên máy sau khi nạp" vp bash -c 'find / -xdev -name "clinicai_production_*" 2>/dev/null | grep -q .'

echo
echo "ĐẠT $DAT · HỎNG $HONG"
[ "$HONG" = 0 ]
