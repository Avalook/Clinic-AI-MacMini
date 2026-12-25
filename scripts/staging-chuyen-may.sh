#!/usr/bin/env bash
# CHUYỂN staging.dr4women.io.vn GIỮA VPS VÀ MÁY VĂN PHÒNG (25/12/2026).
#
# Chạy TRÊN VPS PROD, từ thư mục staging (~/clinicai-staging):
#
#   ./scripts/staging-chuyen-may.sh                xem đang trỏ đâu, không đổi gì
#   ./scripts/staging-chuyen-may.sh van-phong      sang máy văn phòng (10.77.0.2:8080)
#   ./scripts/staging-chuyen-may.sh vps            quay về staging trên VPS
#
# Chỉ đổi MỘT dòng trong caddy/them/staging.caddy của Caddy prod. Không đụng dữ
# liệu, không tắt/bật staging nào: hai bên phải đang chạy thì mới đổi qua lại được.
#
# Trước khi đổi: đích phải trả trang đăng nhập (gọi từ trong chính Caddy prod), prod
# không đang deploy, ngoài giờ khám. Sau khi đổi: prod và staging phải mở được từ
# ngoài, không thì tự trả lại đích cũ.
#
# Biến: STAGING_DICH_VAN_PHONG  địa chỉ WireGuard:cổng (mặc định 10.77.0.2:8080)

set -euo pipefail

STAGING_DIR="${STAGING_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
STAGING_ENV_FILE="${STAGING_ENV_FILE:-$STAGING_DIR/.env.staging}"
# shellcheck source=lib/staging-chung.sh
. "$STAGING_DIR/scripts/lib/staging-chung.sh"
# shellcheck source=lib/staging-site.sh
. "$STAGING_DIR/scripts/lib/staging-site.sh"

STAGING_DICH_VAN_PHONG="${STAGING_DICH_VAN_PHONG:-10.77.0.2:8080}"

kiem_ten_staging
[ "$STAGING_KIEU" = "chung" ] || dung "script này chạy trên VPS prod, không phải máy văn phòng."

DANG="$(site_staging_dang_tro)"
case "${1:-}" in
    '')        echo "$STAGING_TEN_MIEN đang trỏ: ${DANG:-(chưa có site)}"
               echo "Đổi: $0 van-phong | $0 vps"; exit 0 ;;
    vps)       DICH="$STG_SITE_DICH_VPS" ;;
    van-phong) DICH="$STAGING_DICH_VAN_PHONG"
               la_dia_chi_rieng "${DICH%:*}" && [[ "${DICH##*:}" =~ ^[0-9]{2,5}$ ]] || \
                   dung "STAGING_DICH_VAN_PHONG='$DICH' phải là <địa chỉ WireGuard>:<cổng>." ;;
    *)         dung "không hiểu '$1' — dùng: van-phong | vps" ;;
esac

buoc "1/3  Chốt trước khi đổi (đang trỏ: ${DANG:-chưa có site})"
[ ! -e "$PROD_DEPLOY_LOCK" ] || dung "prod đang deploy ($PROD_DEPLOY_LOCK) — chờ xong rồi chạy lại."
# Deploy xanh-lam bị giết giữa chừng để lại bản tạm và Caddy đang trỏ vào nó: nạp lại
# cấu hình lúc này là đẩy khách về bản chính có thể đang hỏng.
[ -z "$(docker ps -q --filter "label=com.docker.compose.project=${PROD_APP_PROJECT}" \
    --filter "label=com.docker.compose.service=dashboard-moi")" ] || \
    dung "prod còn bản tạm của một lần deploy (dashboard-moi) — chạy xong deploy prod trước."
if dang_gio_kham; then
    [ "${CHO_PHEP_GIO_KHAM:-0}" = "1" ] || \
        dung "đang giờ khám ($GIO_KHAM_MO_TA) — việc này nạp lại Caddy của prod, chờ sau ${GIO_KHAM_DEN}h."
    canh "ĐANG GIỜ KHÁM ($GIO_KHAM_MO_TA) — tiếp tục vì CHO_PHEP_GIO_KHAM=1."
fi
CID="$(cid_caddy_prod)"
[ -n "$CID" ] || dung "không thấy Caddy prod đang chạy."
[ "$DICH" != "$STG_SITE_DICH_VPS" ] || { tao_mang_cau; noi_caddy_prod_vao_cau; }
docker exec "$CID" wget -q -T 10 -O /dev/null --header "Host: $STAGING_TEN_MIEN" "http://$DICH/login" || \
    dung "từ Caddy prod gọi http://$DICH/login không được — staging bên đó chưa chạy, hoặc WireGuard chưa thông. Chưa đổi gì."
xong "$DICH trả trang đăng nhập"

buoc "2/3  Đổi đích của $STAGING_TEN_MIEN"
doi_site_staging "$DICH"

buoc "3/3  Kiểm từ ngoài"
OK=0
for _ in 1 2 3 4 5; do
    PROD_MA="$(ma_web_prod)"
    STG_MA="$(ma_web "https://$STAGING_TEN_MIEN/login")"
    if [ "$STG_MA" = "200" ] && { [ "$PROD_MA" = "200" ] || [ "$PROD_MA" = "khong-ro" ]; }; then OK=1; break; fi
    sleep "${STG_SITE_NGHI:-3}"
done
if [ "$OK" != "1" ]; then
    canh "prod /login → $PROD_MA · staging /login → $STG_MA"
    [ "$SITE_DOI" = "1" ] || dung "site vốn đã trỏ $DICH, lần chạy này không đổi gì — kiểm hai địa chỉ trên."
    hoan_site_staging
    dung "đã trả lại đích cũ (${DANG:-không có site})."
fi
xong "prod /login → $PROD_MA · staging /login → $STG_MA"

echo
echo "XONG — https://$STAGING_TEN_MIEN đang chạy ở: ${1}"
if [ "$1" = "van-phong" ]; then
    echo "Việc tiếp theo (docs/STAGING.md, mục máy văn phòng): dừng staging cũ trên VPS, rồi mới bật Drive ở máy văn phòng."
else
    echo "Nhớ tắt Drive ở máy văn phòng (docs/STAGING.md): hai bản cùng đọc một thư mục thử là giành tệp của nhau."
fi
