#!/usr/bin/env bash
# NỐI VPS PROD ↔ MÁY VĂN PHÒNG BẰNG WIREGUARD (25/12/2026) — cho staging kiểu van-phong.
#
# Chạy bằng sudo, trên TỪNG máy, theo thứ tự:
#   1. cả hai máy:       sudo ./scripts/noi-wireguard-staging.sh khoa
#                        → in khoá CÔNG KHAI (gửi cho nhau được; khoá riêng ở lại máy)
#   2. VPS:              sudo ./scripts/noi-wireguard-staging.sh vps <khoá công khai máy văn phòng>
#   3. máy văn phòng:    sudo ./scripts/noi-wireguard-staging.sh van-phong <khoá công khai VPS> <địa chỉ VPS>
#
# AI GỌI ĐƯỢC GÌ (tường lửa viết ngay trong wg0.conf, bật/tắt cùng đường nối):
#   VPS → máy văn phòng:  chỉ cổng web staging (8080). Không SSH, không cổng khác.
#   máy văn phòng → VPS:  chỉ những cổng ufw của VPS vốn đã mở (SSH để kéo bản sao
#                         lưu). Không container nào của prod: database, API đều chặn.
#   Máy văn phòng là bên chủ động gọi ra, nên router văn phòng không cần mở cổng.
#
# Gỡ:  sudo systemctl disable --now wg-quick@wg0

set -euo pipefail

GOC="${WG_GOC:-/etc/wireguard}"          # đổi được để thử trong container
CONF="$GOC/wg0.conf"
KHOA="$GOC/clinicai-staging.key"
DAU="# clinicai-staging — sinh bởi scripts/noi-wireguard-staging.sh"
CONG_WG=51820
CONG_WEB=8080
IP_VPS=10.77.0.1
IP_VP=10.77.0.2

dung() { printf '\033[31m!! DỪNG: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" = "0" ] || dung "chạy bằng sudo."
command -v wg >/dev/null 2>&1 || {
    echo "==> Cài wireguard-tools"
    apt-get update -qq && apt-get install -y -qq wireguard-tools >/dev/null
}
umask 077
mkdir -p "$GOC"

kiem_khoa() {
    [[ "${1:-}" =~ ^[A-Za-z0-9+/]{43}=$ ]] || dung "khoá công khai '${1:-}' không đúng dạng (44 ký tự, kết thúc bằng =)."
    [ -f "$KHOA" ] || dung "máy này chưa có khoá — chạy bước 1 trước: $0 khoa"
    [ "$1" != "$(wg pubkey < "$KHOA")" ] || dung "đó là khoá của CHÍNH máy này — cần khoá của máy bên kia."
}

# Ghi wg0.conf (stdin) rồi bật. wg0 của việc khác thì không đụng.
bat() {
    if [ -f "$CONF" ]; then
        grep -qF "$DAU" "$CONF" || dung "$CONF đã có và không do script này viết — không đè."
        cp "$CONF" "$CONF.bak.$(date +%Y%m%d%H%M%S)"
    elif ip -4 route show 10.77.0.0/24 2>/dev/null | grep -q .; then
        dung "dải 10.77.0.0/24 đang có người dùng trên máy này."
    fi
    { echo "$DAU"; cat; } > "$CONF"
    [ "${WG_CHI_GHI:-0}" != "1" ] || { echo "(chỉ ghi $CONF, không bật)"; return 0; }
    systemctl enable wg-quick@wg0 >/dev/null 2>&1
    systemctl restart wg-quick@wg0 || dung "WireGuard không lên — xem: journalctl -u wg-quick@wg0 -n 30"
}

case "${1:-}" in
khoa)
    [ -f "$KHOA" ] || wg genkey > "$KHOA"
    echo "Khoá công khai của máy này:"
    wg pubkey < "$KHOA"
    ;;
vps)
    kiem_khoa "${2:-}"
    # Bảng mangle, không phải filter: Docker tự chen luật lên đầu filter/FORWARD mỗi
    # lần khởi động, còn mangle chạy trước và không ai đụng. Chỉ chặn kết nối MỚI từ
    # phía văn phòng; trả lời cho kết nối do VPS mở vẫn qua.
    bat <<EOF
[Interface]
Address = $IP_VPS/24
ListenPort = $CONG_WG
PostUp = wg set %i private-key $KHOA
PostUp = iptables -t mangle -A FORWARD -i %i -m conntrack --ctstate NEW -j DROP
PostDown = iptables -t mangle -D FORWARD -i %i -m conntrack --ctstate NEW -j DROP

[Peer]
PublicKey = $2
AllowedIPs = $IP_VP/32
EOF
    if command -v ufw >/dev/null 2>&1 && ufw status | grep -q '^Status: active'; then
        ufw allow "$CONG_WG/udp" comment 'WireGuard staging van phong' >/dev/null
        echo "ufw: đã mở $CONG_WG/udp"
    fi
    echo "XONG — VPS là $IP_VPS, chờ máy văn phòng gọi tới cổng $CONG_WG/udp."
    ;;
van-phong)
    kiem_khoa "${2:-}"
    [[ "${3:-}" =~ ^[0-9]+(\.[0-9]+){3}$ ]] || dung "thiếu địa chỉ IPv4 của VPS (tham số thứ ba)."
    bat <<EOF
[Interface]
Address = $IP_VP/24
PostUp = wg set %i private-key $KHOA
PostUp = iptables -t mangle -A FORWARD -i %i -p tcp -m conntrack --ctstate NEW --ctorigdstport $CONG_WEB -j ACCEPT
PostUp = iptables -t mangle -A FORWARD -i %i -m conntrack --ctstate NEW -j DROP
PostUp = iptables -t mangle -A INPUT -i %i -m conntrack --ctstate NEW -j DROP
PostDown = iptables -t mangle -D FORWARD -i %i -p tcp -m conntrack --ctstate NEW --ctorigdstport $CONG_WEB -j ACCEPT
PostDown = iptables -t mangle -D FORWARD -i %i -m conntrack --ctstate NEW -j DROP
PostDown = iptables -t mangle -D INPUT -i %i -m conntrack --ctstate NEW -j DROP

[Peer]
PublicKey = $2
Endpoint = $3:$CONG_WG
AllowedIPs = $IP_VPS/32
PersistentKeepalive = 25
EOF
    if [ "${WG_CHI_GHI:-0}" != "1" ]; then
        # Docker phải lên SAU WireGuard: Caddy staging nghe đúng địa chỉ của wg0, chưa
        # có địa chỉ thì container không mở được cổng và Docker không thử lại.
        mkdir -p /etc/systemd/system/docker.service.d
        printf '%s\n' '[Unit]' 'Wants=wg-quick@wg0.service' 'After=wg-quick@wg0.service' \
            > /etc/systemd/system/docker.service.d/cho-wireguard.conf
        chmod 644 /etc/systemd/system/docker.service.d/cho-wireguard.conf
        systemctl daemon-reload
        for _ in $(seq 1 15); do
            [ "$(wg show wg0 latest-handshakes | awk '{print $2}')" != "0" ] && break
            sleep 2
        done
        [ "$(wg show wg0 latest-handshakes | awk '{print $2}')" != "0" ] || \
            dung "chưa bắt tay được với VPS sau 30 giây — bước 2 đã chạy trên VPS chưa, khoá đã đúng chưa?"
    fi
    echo "XONG — máy này là $IP_VP, đã nối tới VPS ($IP_VPS)."
    ;;
*)
    dung "dùng: $0 khoa | vps <khoá> | van-phong <khoá> <địa chỉ VPS>"
    ;;
esac
