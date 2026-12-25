# shellcheck shell=bash
# SITE STAGING TRÊN CADDY PROD — chỗ DUY NHẤT viết caddy/them/staging.caddy và nạp
# lại Caddy của phòng khám. `source` sau staging-chung.sh, không chạy.
#
#   scripts/staging-dung-lan-dau.sh   lần đầu, staging chung VPS
#   scripts/staging-chuyen-may.sh     đổi đích giữa VPS và máy văn phòng
#
# Đây là tệp duy nhất của staging mà hỏng thì chạm tới khách, nên: sao lưu → kiểm
# (`caddy validate`) → nạp → chờ khoẻ; hỏng ở đâu cũng tự trả lại site cũ.

STG_SITE_DICH_VPS="clinicai-staging-cong:80"
CADDY_PROD_SOCK="/run/caddy-admin.sock"
SITE_DOI=0       # 1 = lần gọi này đã đổi site
SITE_LUU=""      # bản sao của site trước khi đổi (rỗng = trước đó chưa có site)

_site_tep() { printf '%s/caddy/them/staging.caddy\n' "$PROD_DIR"; }

# Đích site staging đang trỏ, vd "clinicai-staging-cong:80". Rỗng = chưa có site.
site_staging_dang_tro() {
    sed -n 's/^[[:space:]]*reverse_proxy[[:space:]]*\([^[:space:]]*\).*/\1/p' "$(_site_tep)" 2>/dev/null | head -1
}

# Nạp cấu hình đang nằm trên đĩa vào Caddy prod.
#   0  đã nạp, Caddy khoẻ
#   2  không nạp được, Caddy CHƯA bị đụng (vẫn chạy cấu hình cũ)
#   1  đã khởi động lại mà chưa khoẻ
# Có cổng đổi cấu hình (socket trong container) thì `caddy reload`, không ngắt ai;
# Caddy đời `admin off` thì phải khởi động lại, đứt ~1–2 giây.
_nap_caddy_prod() {
    local cid="$1"
    docker exec "$cid" caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile \
        >/dev/null 2>&1 || return 2
    if docker exec "$cid" test -S "$CADDY_PROD_SOCK" 2>/dev/null; then
        docker exec "$cid" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile \
            --address "unix/$CADDY_PROD_SOCK" >/dev/null 2>&1 || return 2
        return 0
    fi
    docker restart "$cid" >/dev/null || return 1
    for _ in $(seq 1 30); do
        [ "$(docker inspect -f '{{.State.Health.Status}}' "$cid")" = "healthy" ] && return 0
        sleep "${STG_SITE_NGHI:-2}"
    done
    return 1
}

# Trả site về bản trước lần đổi. Tham số: mã _nap_caddy_prod vừa trả (2 = Caddy chưa
# bị đụng, chỉ cần trả tệp).
hoan_site_staging() {
    local cid
    if [ -n "$SITE_LUU" ]; then cp "$SITE_LUU" "$(_site_tep)"; else rm -f "$(_site_tep)"; fi
    SITE_DOI=0
    [ "${1:-1}" != "2" ] || return 0
    cid="$(cid_caddy_prod)"
    [ -n "$cid" ] && _nap_caddy_prod "$cid" || \
        dung "đã trả lại site staging cũ nhưng Caddy PROD chưa khoẻ — kiểm NGAY: docker logs --tail 50 ${cid:-<Caddy prod không chạy>}"
}

# doi_site_staging <đích host:cổng> — site staging trỏ đúng đích và Caddy prod đã nhận.
# Đang trỏ đúng rồi thì không đụng gì. Hỏng thì tự trả lại rồi dừng.
doi_site_staging() {
    local dich="$1" cid tep moi luc ma=0
    cid="$(cid_caddy_prod)"
    [ -n "$cid" ] || dung "không thấy Caddy prod đang chạy."
    docker exec "$cid" test -d /etc/caddy/them || \
        dung "Caddy prod chưa gắn caddy/them — deploy prod bản có thư mục này trước."
    tep="$(_site_tep)"
    [ -d "$(dirname "$tep")" ] || dung "thiếu $(dirname "$tep") — prod chưa ở bản có caddy/them."
    moi="$(mktemp)"
    sed -e "s/__STAGING_TEN_MIEN__/$STAGING_TEN_MIEN/" -e "s/__STAGING_DICH__/$dich/" \
        "$STAGING_DIR/caddy/staging-tren-prod.caddy.mau" > "$moi"
    # So phần có nghĩa: chỉ đổi lời giải thích trong mẫu thì không nạp lại Caddy prod.
    if [ -f "$tep" ] && [ "$(grep -v '^#' "$moi")" = "$(grep -v '^#' "$tep")" ]; then
        rm -f "$moi"
        xong "site staging đã trỏ $dich — không đụng Caddy prod"
        return 0
    fi
    luc="$(date +%Y%m%d%H%M%S)"
    # Sao lưu trước khi sửa: Caddyfile prod đang chạy + site cũ (nếu có).
    docker exec "$cid" cat /etc/caddy/Caddyfile > "$(dirname "$tep")/Caddyfile.bak.$luc"
    SITE_LUU=""
    if [ -f "$tep" ]; then SITE_LUU="$tep.bak.$luc"; cp "$tep" "$SITE_LUU"; fi
    install -m 644 "$moi" "$tep"
    rm -f "$moi"
    SITE_DOI=1
    _nap_caddy_prod "$cid" || ma=$?
    if [ "$ma" -ne 0 ]; then
        hoan_site_staging "$ma"
        dung "Caddy prod không nhận site mới (trỏ $dich) — đã trả lại site cũ, prod giữ nguyên."
    fi
    xong "site staging đã trỏ $dich, Caddy prod khoẻ"
}

# Mã HTTP của một URL, gõ như người ngoài (qua tên miền + TLS).
ma_web() { curl -s -o /dev/null -w '%{http_code}' --max-time 20 "$1" || echo loi; }

# Trang đăng nhập PROD còn 200? In mã. Không biết tên miền prod thì in "khong-ro".
ma_web_prod() {
    local site
    site="$(env_get "$PROD_DIR/.env.prod" SITE_ADDRESS)"
    case "$site" in ''|:*) echo khong-ro ;; *) ma_web "https://$site/login" ;; esac
}
