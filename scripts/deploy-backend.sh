#!/bin/bash
# Deploy the ClinicAI stack — chạy NGAY TRÊN VPS prod (clinic-vps-moi,
# /home/clinicai/clinicai). Script dùng docker của máy gõ lệnh.
#   DEPLOY_EXPECTED_SHA=<40 ký tự> ./scripts/deploy-backend.sh prod
#                                         # branch main, ĐÚNG commit đã soát → prod stack
#   ./scripts/deploy-backend.sh staging   # tag staging-* → staging stack
#
# prod BẮT BUỘC có DEPLOY_EXPECTED_SHA: SHA lấy từ báo cáo CI/lần thử staging,
# KHÔNG tính bằng `git rev-parse HEAD` ngay trên VPS (làm vậy là ghim vào bất
# cứ thứ gì đang nằm đó, tức không ghim gì). Không có cờ nào bỏ qua được.
# prod DỪNG trong giờ khám (thứ 2–6 16h–23h, thứ 7–CN 7h–23h giờ VN) trừ khi có
# DEPLOY_KHAN_LY_DO="<lý do>" — xem khối GIỜ KHÁM bên dưới.
# prod DỪNG nếu bản mới không chứa bản đang chạy (đè mất tính năng) trừ khi có
# DEPLOY_CHO_DE_LY_DO="<lý do>" — xem scripts/lib/prod-chan-de.sh.
#
# Flow: verify exact source → build → up → health → rollback.
# DEPLOY_KIEU=xanh-lam (trong .env.prod, hoặc đứng đầu lệnh): dựng bản mới song song
# rồi mới chuyển khách sang, nhân viên không thấy 502 — docs/DEPLOY-XANH-LAM.md.
# Mặc định `thuong`: tạo lại container tại chỗ như trước nay.
# CLINIC_ENV_DIR may point at a separate secrets directory (used by CI checkouts).
# DB migrations are NOT run here — sao lưu trước, rồi áp riêng bằng
# scripts/apply-pending-migrations.sh (có người xem). Decoupling schema from code
# deploy keeps deploys safe.
set -euo pipefail

ENVN="${1:-}"
case "$ENVN" in
  prod) EXPECTED_REF="branch main"; EXPECTED_APP_ENV="production" ;;
  staging) EXPECTED_REF="tag staging-*"; EXPECTED_APP_ENV="staging" ;;
  *) echo "usage: $0 [prod|staging]" >&2; exit 2 ;;
esac

# Trunk-based (see CLAUDE.md): `main` is the only long-lived branch, and staging
# deploys a tag. So the source check below is on a ref PATTERN, not a branch
# name — a tag checkout is a detached HEAD and has no branch to compare at all.
ref_is_expected() {
  case "$ENVN:$1" in
    prod:main) return 0 ;;
    staging:staging-*) return 0 ;;
    *) return 1 ;;
  esac
}

export PATH="${CLINIC_PATH_PREFIX:-/opt/homebrew/bin:/usr/local/bin}:$PATH"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"

PROJECT="clinicai_${ENVN}"
TAG="$ENVN"
ENV_DIR="${CLINIC_ENV_DIR:-$REPO}"
SOURCE_ENV_FILE="${ENV_DIR}/.env.${ENVN}"
ENV_FILE="$SOURCE_ENV_FILE"

[ -f "$SOURCE_ENV_FILE" ] || { echo "!! missing $SOURCE_ENV_FILE (fill from ${SOURCE_ENV_FILE}.example)" >&2; exit 1; }

LOCK_DIR="${CLINIC_DEPLOY_LOCK:-/tmp/clinicai-deploy.lock}"
if ! mkdir "$LOCK_DIR" 2>/dev/null; then
  echo "!! another ClinicAI deploy is active ($LOCK_DIR)" >&2
  exit 1
fi
trap 'rmdir "$LOCK_DIR" 2>/dev/null || true' EXIT INT TERM

echo "==> [1/6] verify source + environment"
if [ -n "$(git status --porcelain --untracked-files=normal)" ] && [ "${DEPLOY_ALLOW_DIRTY:-0}" != "1" ]; then
  echo "!! refusing to deploy a dirty worktree (set DEPLOY_ALLOW_DIRTY=1 only for an intentional emergency)" >&2
  exit 1
fi

# GHIM SHA (15/10/2026). Trước đây thiếu DEPLOY_EXPECTED_SHA thì script âm thầm
# `git pull --ff-only` rồi deploy luôn: người đã soát một SHA, `checkout -B main
# <sha>`, gõ deploy — và nhận về commit MỚI HƠN chưa ai soát (đã xảy ra 01/10).
# Nay prod không có đường nào kéo thêm commit: thiếu SHA là dừng.
if [ "$ENVN" = "prod" ] && [ -z "${DEPLOY_EXPECTED_SHA:-}" ]; then
  echo "!! prod phải ghim commit đã soát: đặt DEPLOY_EXPECTED_SHA=<40 ký tự SHA>" >&2
  echo "   (SHA lấy từ báo cáo CI / lần thử staging — KHÔNG tính bằng git rev-parse HEAD ngay trên VPS)" >&2
  exit 2
fi

if [ -n "${DEPLOY_EXPECTED_SHA:-}" ]; then
  # Đủ 40 ký tự: SHA rút gọn khớp theo tiền tố là cách ghim nhầm lẫn khó thấy.
  [[ "$DEPLOY_EXPECTED_SHA" =~ ^[0-9a-f]{40}$ ]] || {
    echo "!! DEPLOY_EXPECTED_SHA phải là SHA đầy đủ 40 ký tự chữ thường (nhận: $DEPLOY_EXPECTED_SHA)" >&2
    exit 2
  }
  ACTUAL_SHA="$(git rev-parse HEAD)"
  [ "$ACTUAL_SHA" = "$DEPLOY_EXPECTED_SHA" ] || {
    echo "!! checkout SHA $ACTUAL_SHA does not match requested $DEPLOY_EXPECTED_SHA" >&2
    exit 1
  }
fi

# Nhánh/tag đang đứng PHẢI đúng loại của môi trường — kể cả khi đã ghim SHA, vì
# SHA đúng mà nằm trên nhánh lạ vẫn là bản chưa qua cổng của `main`.
# DEPLOY_SOURCE_REF (nếu đặt) khai ref thay cho việc dò từ checkout, dùng cho
# checkout tách (detached) do công cụ ngoài tạo ra.
CURRENT_REF="${DEPLOY_SOURCE_REF:-$(git branch --show-current)}"
if [ -z "$CURRENT_REF" ]; then
  # Detached HEAD — the normal shape of a staging deploy. Accept it only when
  # HEAD sits exactly on a tag, so the release has a name a human can say out
  # loud in the runbook, not just a SHA nobody will recognise later.
  CURRENT_REF="$(git describe --tags --exact-match HEAD 2>/dev/null || true)"
fi
ref_is_expected "$CURRENT_REF" || {
  echo "!! $ENVN must deploy from $EXPECTED_REF (currently ${CURRENT_REF:-detached, not on a tag})" >&2
  exit 1
}

# GIỜ KHÁM — prod dừng TRƯỚC khi dựng gì. Deploy tạo lại container: nhân viên
# đang đón khách thấy lỗi 502 khoảng một phút. 20/11/2026 đã deploy 16:23 thứ 6
# giữa ca vì tưởng script chặn (hồi đó chỉ deploy-staging.sh chặn). Khung giờ:
# scripts/lib/gio-kham.sh, dùng chung với staging.
# Sửa khẩn không chờ được: DEPLOY_KHAN_LY_DO="<lý do, ≥ 10 ký tự>" — đi tiếp, in
# cảnh báo, ghi lý do vào mốc deploy (màn Ops). Cố ý KHÔNG nhận CHO_PHEP_GIO_KHAM=1
# của staging: khẩn ở prod phải viết ra vì sao.
DEPLOY_KHAN_GHI=""
if [ "$ENVN" = "prod" ]; then
  # shellcheck source=lib/gio-kham.sh
  . "$REPO/scripts/lib/gio-kham.sh"
  if dang_gio_kham; then
    # Lý do đi vào JSON của mốc deploy: bỏ nháy kép, gạch chéo, mọi ký tự điều khiển.
    LY_DO_KHAN="$(printf '%s' "${DEPLOY_KHAN_LY_DO:-}" | tr '\r\n\t' '   ' | tr -d '"\\[:cntrl:]' \
      | sed 's/^ *//; s/ *$//')"
    if [ "${#LY_DO_KHAN}" -lt 10 ]; then
      echo "!! ĐANG GIỜ KHÁM (${GIO_KHAM_MO_TA}): deploy prod dựng lại container —" >&2
      echo "   nhân viên đang đón khách sẽ thấy lỗi 502 khoảng một phút. CHƯA LÀM GÌ." >&2
      echo "   Chạy lại ngoài giờ khám: thứ 2–6 trước ${GIO_KHAM_TU_NGAY_THUONG}h, thứ 7–CN trước ${GIO_KHAM_TU_CUOI_TUAN}h, mọi ngày từ ${GIO_KHAM_DEN}h." >&2
      echo "   Sửa KHẨN không chờ được: thêm lý do (ít nhất 10 ký tự, sẽ hiện ở màn Ops) đứng đầu lệnh:" >&2
      echo "     DEPLOY_KHAN_LY_DO=\"<lý do>\" DEPLOY_EXPECTED_SHA=${DEPLOY_EXPECTED_SHA:-} ./scripts/deploy-backend.sh prod" >&2
      exit 3
    fi
    echo "!! KHẨN: deploy prod TRONG GIỜ KHÁM (${GIO_KHAM_MO_TA}) — nhân viên sẽ thấy lỗi 502 khoảng một phút." >&2
    echo "!! Lý do: ${LY_DO_KHAN}" >&2
    DEPLOY_KHAN_GHI="KHẨN giờ khám: ${LY_DO_KHAN} | "
  fi
fi

# Freeze the exact env revision used by this release in the private secrets
# directory. A rollback must never reuse a newly edited/broken env file.
RELEASE_SHA="$(git rev-parse HEAD)"
# LUÔN chụp mã nguồn của bản này. Trước đây checkout "ghim" dùng thẳng $REPO làm
# nguồn bản phát hành; trên VPS cùng một thư mục đổi SHA sau mỗi lần deploy, nên
# rollback ở lần sau `cd` vào một cây đã là code MỚI — compose của bản mới chạy
# với ảnh của bản cũ. Bản chụp bất biến theo SHA thì rollback đúng bản cũ.
RELEASE_SOURCE_DIR="${ENV_DIR}/.release-source-${ENVN}"
RELEASE_SOURCE="${RELEASE_SOURCE_DIR}/${RELEASE_SHA}"
if [ ! -d "$RELEASE_SOURCE" ]; then
  # Bản chụp chỉ xuất hiện sau `mv` nguyên khối, nên thư mục đã có = đã đủ.
  rm -rf "${RELEASE_SOURCE}.tmp"
  mkdir -p "$RELEASE_SOURCE_DIR" "${RELEASE_SOURCE}.tmp"
  git archive HEAD | tar -x -C "${RELEASE_SOURCE}.tmp"
  mv "${RELEASE_SOURCE}.tmp" "$RELEASE_SOURCE"
fi
if command -v shasum >/dev/null 2>&1; then
  ENV_HASH="$(shasum -a 256 "$SOURCE_ENV_FILE" | awk '{print $1}')"
else
  ENV_HASH="$(sha256sum "$SOURCE_ENV_FILE" | awk '{print $1}')"
fi
RELEASE_ENV_DIR="${ENV_DIR}/.release-env-${ENVN}"
mkdir -p "$RELEASE_ENV_DIR"
chmod 700 "$RELEASE_ENV_DIR"
ENV_FILE="${RELEASE_ENV_DIR}/${RELEASE_SHA}-${ENV_HASH}.env"
if [ ! -f "$ENV_FILE" ]; then
  cp "$SOURCE_ENV_FILE" "${ENV_FILE}.tmp"
  chmod 600 "${ENV_FILE}.tmp"
  mv "${ENV_FILE}.tmp" "$ENV_FILE"
fi
export CLINIC_ENV_FILE="$ENV_FILE"

# Log vào journald — GIỮ ĐƯỢC QUA DEPLOY (27/09/2026, xem đầu
# docker-compose.journald.yml). Chỉ khi máy chủ có journal LƯU BỀN; máy dev /
# Docker Desktop không có journald nên giữ json-file. Gọi lại ở đường rollback
# vì thư mục bản cũ có thể chưa có file này.
file_log() {
  LOG_FILES=()
  if [ -d /var/log/journal ] && [ -f docker-compose.journald.yml ]; then
    LOG_FILES=(-f docker-compose.yml -f docker-compose.journald.yml)
    export XL_LOG_DRIVER=journald
  fi
  # Lớp thêm bản song song tạm. Thư mục bản cũ (đường rollback) có thể chưa có tệp này.
  if [ "$KIEU" = "xanh-lam" ] && [ -f docker-compose.xanh-lam.yml ]; then
    [ ${#LOG_FILES[@]} -gt 0 ] || LOG_FILES=(-f docker-compose.yml)
    LOG_FILES+=(-f docker-compose.xanh-lam.yml)
  fi
}

env_value() {
  local key="$1"
  grep -E "^${key}=" "$ENV_FILE" | head -1 | cut -d= -f2- || true
}

KIEU="${DEPLOY_KIEU:-$(env_value DEPLOY_KIEU)}"
KIEU="${KIEU:-thuong}"
case "$KIEU" in
  thuong|xanh-lam) ;;
  *) echo "!! DEPLOY_KIEU phải là thuong hoặc xanh-lam (đang: $KIEU)" >&2; exit 2 ;;
esac
# Nạp ở cả kiểu thường: lần xanh-lam trước có thể dừng dở, khách còn ở bản tạm.
# Kiểm tệp trước: bash 3.2 (Mac) `source` tệp thiếu là thoát MÃ 0 khi có trap EXIT.
[ -f "$REPO/scripts/lib/xanh-lam.sh" ] || { echo "!! thiếu scripts/lib/xanh-lam.sh" >&2; exit 2; }
# shellcheck source=lib/xanh-lam.sh
. "$REPO/scripts/lib/xanh-lam.sh"

file_log
COMPOSE=(docker compose --env-file "$ENV_FILE" -p "$PROJECT" ${LOG_FILES[@]+"${LOG_FILES[@]}"})
echo "==> log container: ${XL_LOG_DRIVER:-json-file} · kiểu deploy: $KIEU"

[ "$(env_value APP_ENV)" = "$EXPECTED_APP_ENV" ] || {
  echo "!! APP_ENV in $ENV_FILE must be $EXPECTED_APP_ENV" >&2
  exit 1
}
[ "$(env_value COMPOSE_PROJECT_NAME)" = "$PROJECT" ] || {
  echo "!! COMPOSE_PROJECT_NAME in $ENV_FILE must be $PROJECT" >&2
  exit 1
}
[ "$(env_value IMAGE_TAG)" = "$TAG" ] || {
  echo "!! IMAGE_TAG in $ENV_FILE must be $TAG" >&2
  exit 1
}
for required in SITE_ADDRESS SUPABASE_URL SUPABASE_ANON_KEY SUPABASE_SERVICE_ROLE_KEY DATABASE_URL BACKEND_API_KEY; do
  value="$(env_value "$required")"
  if [ -z "$value" ] || [[ "$value" == *"<"* ]]; then
    echo "!! required setting $required is empty or still a placeholder in $ENV_FILE" >&2
    exit 1
  fi
done

profile_enabled() {
  case ",${1// /}," in *",$2,"*) return 0 ;; *) return 1 ;; esac
}

# Reconcile every intentionally enabled optional service as part of the same
# release. This prevents workers/relay/tunnel containers from remaining on an
# old image merely because Compose profiles are opt-in.
ENABLED_PROFILES="$(env_value COMPOSE_PROFILES)"
if [ -n "$(env_value TUNNEL_TOKEN)" ]; then
  ENABLED_PROFILES="${ENABLED_PROFILES:+${ENABLED_PROFILES},}cloudflare"
fi
# Profile `workers` (RabbitMQ + worker) đã gỡ 24/11/2026 — còn ai đặt nó thì dừng,
# đừng để compose im lặng bỏ qua một profile không còn service nào.
if profile_enabled "$ENABLED_PROFILES" workers; then
  echo "!! COMPOSE_PROFILES có 'workers' — profile này đã gỡ (RabbitMQ). Bỏ nó khỏi $ENV_FILE; relay thông báo dùng 'notifications'." >&2
  exit 1
fi
if [ -n "$ENABLED_PROFILES" ]; then
  export COMPOSE_PROFILES="$ENABLED_PROFILES"
else
  unset COMPOSE_PROFILES 2>/dev/null || true
fi

"${COMPOSE[@]}" config --quiet

# ── Thư mục ổ bind phải TỒN TẠI TRƯỚC, và thuộc về người deploy ──────────────
#
# CHUYỆN ĐÃ XẢY RA (đo 08/08/2026). `.media/production` không tồn tại lúc `up`
# đầu tiên, nên Docker tự tạo nó — bằng quyền của daemon, tức **root**, chế độ
# 755. Container thì chạy bằng `appuser` (uid 1000). Kết quả:
#
#     docker exec … touch /var/lib/clinicai/media/x  →  Permission denied
#
# Backend KHÔNG GHI NỔI một tấm ảnh siêu âm nào, suốt từ ngày dựng. Và nó hỏng
# im lặng theo kiểu tệ nhất: không ai upload nên không ai gặp lỗi, cho tới hôm
# tính năng được bật lên và mọi lần tải đều trả 500.
#
# `mkdir -p` chạy bằng chính người deploy (uid 1000 = appuser trong ảnh) nên
# Docker gắn vào một thư mục đã có, đúng chủ. Chạy lại bao nhiêu lần cũng không
# đổi gì thêm.
MEDIA_BIND="$(env_value MEDIA_DIR)"
MEDIA_BIND="${MEDIA_BIND:-./.media}"
# Ổ VPS của tệp kết quả (01/10/2026): tải lên ghi vào đây trước, container
# day-tep đẩy sang kho CFS sau. Cùng luật "tạo trước bằng người deploy".
MEDIA_LOCAL_BIND="$(env_value MEDIA_LOCAL_DIR)"
MEDIA_LOCAL_BIND="${MEDIA_LOCAL_BIND:-./.media-vps}"
OPS_BIND="$(env_value OPS_STATUS_DIR)"
OPS_BIND="${OPS_BIND:-./.ops-status}"
APP_ENV_VALUE="$(env_value APP_ENV)"

# Giải một đường dẫn cấu hình thành đường tuyệt đối. Tách thành hàm vì cuối
# script còn cần lại thư mục ops để ghi mốc deploy — và một luật viết hai lần
# là một luật sẽ lệch nhau ở lần sửa sau.
giai_duong_dan() {
  case "$1" in
    "~/"*) printf '%s\n' "$HOME/${1#\~/}" ;;
    /*)    printf '%s\n' "$1" ;;
    *)     printf '%s\n' "${REPO}/${1#./}" ;;
  esac
}

MEDIA_DIR_DA_GIAI="$(giai_duong_dan "${MEDIA_BIND}/${APP_ENV_VALUE}")"
MEDIA_LOCAL_DIR_DA_GIAI="$(giai_duong_dan "${MEDIA_LOCAL_BIND}/${APP_ENV_VALUE}")"
OPS_DIR_DA_GIAI="$(giai_duong_dan "${OPS_BIND}/${APP_ENV_VALUE}")"
for d in "$MEDIA_DIR_DA_GIAI" "$MEDIA_LOCAL_DIR_DA_GIAI" "$OPS_DIR_DA_GIAI"; do
  mkdir -p "$d" || {
    echo "!! không tạo được thư mục ổ bind: $d" >&2
    exit 1
  }
done

# KHÔNG ĐÈ MẤT PROD — bản mới phải chứa bản đang chạy (mốc deploy-status.json của
# lần trước). Chặn TRƯỚC khi dựng gì. Chuyện 09/12 và lối cố ý đè: lib/prod-chan-de.sh.
CHAN_DE_GHI=""
if [ "$ENVN" = "prod" ]; then
  # shellcheck source=lib/prod-chan-de.sh
  . "$REPO/scripts/lib/prod-chan-de.sh"
  chan_de_prod "${OPS_DIR_DA_GIAI}/deploy-status.json" "$RELEASE_SHA" || exit 4
fi

# ── Lược đồ có đi trước code không ────────────────────────────────────────────
#
# CHUYỆN ĐÃ XẢY RA (06/08). Deploy một bản code đọc tám cột mới của bảng `staff`
# trong khi migration tạo chúng CHƯA được áp. Kết quả: `/api/v1/staff` trả 500,
# màn Quản lý nhân sự trắng — và không có gì trong quy trình deploy nói ra, vì
# health check vẫn xanh: `/health` không chạm bảng đó.
#
# Tách lược đồ khỏi deploy là quyết định ĐÚNG (xem đầu file): schema cần người
# xem, deploy thì không. Nhưng tách mà không kiểm nghĩa là thứ tự đúng phụ thuộc
# vào trí nhớ của người bấm.
#
# CẢNH BÁO, KHÔNG CHẶN: có lần deploy cố ý đi trước migration (code mới chưa
# dùng cột mới). Nhưng nó phải nói ra, và nói TRƯỚC khi dựng ảnh.
if [ -n "${CLINIC_DB_CONTAINER:-}" ]; then
  _applied="$(docker exec "$CLINIC_DB_CONTAINER" \
      psql -U "${PGUSER:-postgres}" -d "${PGDATABASE:-postgres}" \
      -tAc "SELECT version FROM supabase_migrations.schema_migrations" \
      2>/dev/null || true)"
  if [ -n "$_applied" ]; then
    _missing=""
    for _f in "$REPO/supabase/migrations"/*.sql; do
      [ -e "$_f" ] || continue
      _v="$(basename "$_f" | cut -d_ -f1)"
      if ! printf '%s\n' "$_applied" | tr -d ' \r' | grep -qx "$_v"; then
        _missing="$_missing $_v"
      fi
    done
    if [ -n "$_missing" ]; then
      echo ""
      echo "  !! LƯỢC ĐỒ ĐANG ĐI SAU CODE. Migration chưa áp:$_missing"
      echo "     Nếu bản code này đọc cột mới thì endpoint dùng nó sẽ trả 500,"
      echo "     và health check vẫn xanh vì /health không chạm bảng đó."
      echo "     Áp trước: ./scripts/apply-pending-migrations.sh --apply"
      echo ""
    fi
  fi
fi

echo "==> [2/6] snapshot current images for rollback"
# Ảnh của container ĐANG CHẠY, không phải ảnh mang thẻ: lần deploy trước bị giết sau
# bước dựng ảnh thì thẻ đã trỏ sang bản chưa ai chạy. Không có container mới hỏi thẻ.
# (Bị giết SAU `up` mà chưa kịp kiểm khoẻ thì đây vẫn là bản chưa xác minh.)
anh_dang_chay() {
  local cid anh=""
  cid="$("${COMPOSE[@]}" ps -q "$1" 2>/dev/null | head -1 || true)"
  [ -z "$cid" ] || anh="$(docker inspect -f '{{.Image}}' "$cid" 2>/dev/null || true)"
  { [ -n "$anh" ] && docker image inspect -f '{{.Id}}' "$anh" 2>/dev/null; } || \
    docker image inspect -f '{{.Id}}' "clinicai-$1:${TAG}" 2>/dev/null || true
}
OLD_API="$(anh_dang_chay api)"
OLD_DASH="$(anh_dang_chay dashboard)"
# GIỮ ảnh cũ bằng một thẻ riêng (25/12/2026). Kho ảnh containerd (VPS đang dùng) xoá
# ảnh ngay khi mất thẻ cuối, mà bước dựng ảnh dời thẻ :prod sang bản mới — nên lúc
# rollback `docker tag <id cũ>` báo "No such image" và không quay về được.
[ -z "$OLD_API" ]  || docker tag "$OLD_API"  "clinicai-api:${TAG}-truoc"
[ -z "$OLD_DASH" ] || docker tag "$OLD_DASH" "clinicai-dashboard:${TAG}-truoc"
ACTIVE_STATE_FILE="${ENV_DIR}/.active-state-${ENVN}"
PREVIOUS_RELEASE=""
PREVIOUS_ENV_FILE=""
if [ -f "$ACTIVE_STATE_FILE" ]; then
  PREVIOUS_RELEASE="$(grep -E '^source=' "$ACTIVE_STATE_FILE" | head -1 | cut -d= -f2- || true)"
  PREVIOUS_ENV_FILE="$(grep -E '^env=' "$ACTIVE_STATE_FILE" | head -1 | cut -d= -f2- || true)"
  if [ ! -f "$PREVIOUS_RELEASE/docker-compose.yml" ] || [ ! -f "$PREVIOUS_ENV_FILE" ]; then
    PREVIOUS_RELEASE=""
    PREVIOUS_ENV_FILE=""
  fi
fi
PREVIOUS_PROFILES=""
if [ -n "$PREVIOUS_ENV_FILE" ]; then
  PREVIOUS_PROFILES="$(grep -E '^COMPOSE_PROFILES=' "$PREVIOUS_ENV_FILE" | head -1 | cut -d= -f2- || true)"
  if grep -qE '^TUNNEL_TOKEN=.+' "$PREVIOUS_ENV_FILE" 2>/dev/null; then
    PREVIOUS_PROFILES="${PREVIOUS_PROFILES:+${PREVIOUS_PROFILES},}cloudflare"
  fi
fi

if ! xl_don_lan_truoc || { [ "$KIEU" = "xanh-lam" ] && ! xl_kiem_truoc; }; then
  echo "!! CHƯA LÀM GÌ. Deploy kiểu cũ (nhân viên thấy 502 khoảng một phút): thêm DEPLOY_KIEU=thuong đứng đầu lệnh." >&2
  exit 5
fi

echo "==> [3/6] build"
"${COMPOSE[@]}" build

# `compose up` does not remove containers belonging to profiles that were just
# disabled. Remove only those known optional services, while holding the host
# deploy lock, before reconciling the new release.
remove_disabled_services() {
  if ! profile_enabled "$ENABLED_PROFILES" notifications; then
    "${COMPOSE[@]}" rm -sf notification-relay
  fi
  if ! profile_enabled "$ENABLED_PROFILES" cloudflare; then
    "${COMPOSE[@]}" rm -sf cloudflared
  fi
}
remove_disabled_services

# Khách sang bản tạm TRƯỚC khi đụng bản chính. Hỏng thì bản cũ vẫn phục vụ nguyên vẹn.
KHACH_O_TAM=0
if [ "$KIEU" = "xanh-lam" ]; then
  xl_giu_dong_ra "${ENV_DIR}/.deploy-xanh-lam.log"
  xl_len_ban_tam || exit 1
  KHACH_O_TAM=1
elif [ -n "$(xl_cid_tam)" ]; then
  KHACH_O_TAM=1  # lần trước dừng dở và bản chính đang hỏng: lần này sửa nó
fi

echo "==> [4/6] up -d"
# `set -e` would abort the whole script here, which skips the rollback below and
# leaves production DOWN — the one outcome the rollback exists to prevent. A new
# release that cannot even start is exactly when the previous one is needed, so
# the failure is captured and handled instead of ending the run.
UP_OK=1
"${COMPOSE[@]}" up -d || UP_OK=0
if [ "$UP_OK" != "1" ]; then
  echo "!! compose up FAILED for the new release"
fi

# CADDYFILE MỚI PHẢI THẬT SỰ ĐƯỢC NẠP (27/09/2026). Caddyfile gắn vào container
# dạng MỘT FILE: git thay file = inode mới, container vẫn đọc inode CŨ; `up -d`
# không tạo lại Caddy vì cấu hình compose không đổi. Nghĩa là sửa Caddyfile rồi
# deploy "xong" mà Caddy vẫn chạy bản cũ tới lần khởi động lại tình cờ nào đó. So nội dung Caddy ĐANG THẤY với
# file trong repo; khác thì kiểm bản mới bằng chính env của container rồi mới
# restart (chập chờn ~1 giây). Bản mới hỏng thì GIỮ bản cũ đang chạy.
# Khách đang ở bản tạm thì không qua đây: Caddyfile mới được nạp lúc đưa khách về.
if [ "$UP_OK" = "1" ] && [ "$KHACH_O_TAM" = "0" ]; then
  caddy_cid="$("${COMPOSE[@]}" ps -q caddy 2>/dev/null || true)"
  caddy_file="$(env_value CADDY_FILE)"
  caddy_file="${caddy_file:-./caddy/Caddyfile}"
  if [ -n "$caddy_cid" ] && [ -f "$caddy_file" ] && \
     ! docker exec "$caddy_cid" cat /etc/caddy/Caddyfile 2>/dev/null | cmp -s - "$caddy_file"; then
    echo "==> [4a] Caddyfile đổi — kiểm rồi nạp lại Caddy"
    if docker cp "$caddy_file" "$caddy_cid:/tmp/Caddyfile.moi" >/dev/null && \
       docker exec "$caddy_cid" caddy validate --config /tmp/Caddyfile.moi --adapter caddyfile >/dev/null 2>&1; then
      "${COMPOSE[@]}" restart caddy || echo "!! restart caddy failed"
    else
      echo "!! Caddyfile mới KHÔNG hợp lệ — giữ bản đang chạy; sửa rồi deploy lại"
    fi
  fi
fi

# MẠNG CẦU SANG STAGING (01/10/2026). Staging online chạy chung máy: Caddy prod
# giữ TLS cho tên miền staging (caddy/them/staging.caddy) rồi chuyển sang Caddy
# staging qua mạng `clinicai_staging_edge`. Nối bằng `docker network connect`
# (không alias, không khởi động lại) — mất khi container Caddy bị TẠO LẠI, nên
# nối lại ở đây sau mỗi lần deploy prod. Không có mạng (chưa dựng staging) thì
# bỏ qua; hỏng thì chỉ site staging 502, prod không ảnh hưởng.
if [ "$UP_OK" = "1" ] && [ "$ENVN" = "prod" ] && \
   docker network inspect "${STAGING_EDGE_NETWORK:-clinicai_staging_edge}" >/dev/null 2>&1; then
  caddy_cid="$("${COMPOSE[@]}" ps -q caddy 2>/dev/null || true)"
  if [ -n "$caddy_cid" ]; then
    docker network connect "${STAGING_EDGE_NETWORK:-clinicai_staging_edge}" "$caddy_cid" \
      >/dev/null 2>&1 || true
  fi
fi

# RELAY THÔNG BÁO SỐNG QUA DEPLOY. `up -d` chỉ dựng profile mặc định; relay
# nằm trong profile `notifications` nên MỖI lần deploy nó bị bỏ rơi — đo được
# 17/08/2026: sau deploy, relay biến mất và 57 sự kiện xếp hàng câm lặng cho
# tới khi có người dựng tay. Chỉ dựng khi env đã bật cờ: staging chưa bật mà
# cứ dựng thì worker tự thoát (SystemExit) và restart:unless-stopped biến nó
# thành vòng crash-loop.
if grep -q '^NOTIFICATION_RELAY_ENABLED=true' "$ENV_FILE"; then
  echo "==> [4b] notification-relay (profile notifications)"
  "${COMPOSE[@]}" --profile notifications up -d notification-relay \
    || echo "!! relay up failed — tin Telegram sẽ dồn hàng chờ, dựng tay sau"
fi

echo "==> [5/6] health check (up to ~120s)"
health_ok() {
  local svc cid st
  for svc in api dashboard caddy su-kien day-tep; do
    cid="$("${COMPOSE[@]}" ps -q "$svc" 2>/dev/null || true)"
    [ -n "$cid" ] || { echo "   $svc: no container"; return 1; }
    st="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$cid" 2>/dev/null || echo unknown)"
    [ "$st" = "healthy" ] || [ "$st" = "running" ] || { echo "   $svc: $st"; return 1; }
    [ "$st" = "healthy" ] || return 1
  done
  if profile_enabled "$ENABLED_PROFILES" notifications; then
    cid="$("${COMPOSE[@]}" ps -q notification-relay 2>/dev/null || true)"
    [ -n "$cid" ] || return 1
    st="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$cid" 2>/dev/null || echo unknown)"
    [ "$st" = "healthy" ] || [ "$st" = "running" ] || return 1
  fi
  if profile_enabled "$ENABLED_PROFILES" cloudflare; then
    cid="$("${COMPOSE[@]}" ps -q cloudflared 2>/dev/null || true)"
    [ -n "$cid" ] || return 1
    st="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$cid" 2>/dev/null || echo unknown)"
    [ "$st" = "healthy" ] || [ "$st" = "running" ] || return 1
  fi
  return 0
}

wait_for_health() {
  local i
  for i in $(seq 1 24); do
    if health_ok; then echo "   all healthy ✓"; return 0; fi
    sleep 5
  done
  return 1
}

if [ "$UP_OK" = "1" ] && wait_for_health; then DEPLOY_OK=1; fi

if [ "${DEPLOY_OK:-0}" != "1" ]; then
  if [ "$UP_OK" = "1" ]; then
    echo "!! health check FAILED — rolling back"
  else
    echo "!! new release would not start — rolling back"
  fi
  # Mốc deploy chỉ ghi khi thành công — lùi bản thì lý do khẩn chỉ còn ở đây.
  [ -z "$DEPLOY_KHAN_GHI" ] || echo "!! (deploy KHẨN trong giờ khám — lý do: ${LY_DO_KHAN})"
  if [ -n "$OLD_API" ] && [ -n "$OLD_DASH" ] && [ -n "$PREVIOUS_RELEASE" ] && [ -n "$PREVIOUS_ENV_FILE" ]; then
    docker tag "$OLD_API"  "clinicai-api:${TAG}"
    docker tag "$OLD_DASH" "clinicai-dashboard:${TAG}"
    cd "$PREVIOUS_RELEASE"
    export CLINIC_ENV_FILE="$PREVIOUS_ENV_FILE"
    ENABLED_PROFILES="$PREVIOUS_PROFILES"
    if [ -n "$ENABLED_PROFILES" ]; then export COMPOSE_PROFILES="$ENABLED_PROFILES"; else unset COMPOSE_PROFILES 2>/dev/null || true; fi
    file_log
    COMPOSE=(docker compose --env-file "$PREVIOUS_ENV_FILE" -p "$PROJECT" ${LOG_FILES[@]+"${LOG_FILES[@]}"})
    remove_disabled_services
    # Same reason as the release `up` above: if the ROLLBACK cannot start
    # either, `set -e` would kill the script mid-recovery and the operator would
    # see no explanation at all. Say what happened — this is the worst case and
    # the one where a clear message matters most.
    ROLLBACK_UP_OK=1
    if [ "$KHACH_O_TAM" = "1" ]; then
      xl_up_lui || ROLLBACK_UP_OK=0
    else
      "${COMPOSE[@]}" up -d || ROLLBACK_UP_OK=0
    fi
    if [ "$ROLLBACK_UP_OK" != "1" ]; then
      echo "!! rollback compose up failed — the stack is DOWN, intervene manually" >&2
    elif wait_for_health; then
      echo "   rollback health verified. Investigate the failed release logs."
      if [ "$KHACH_O_TAM" = "1" ] && xl_ve_ban_chinh "$PREVIOUS_RELEASE"; then KHACH_O_TAM=0; fi
    else
      echo "!! rollback was attempted but health verification FAILED" >&2
    fi
    [ "$KHACH_O_TAM" = "0" ] || xl_loi "bản tạm (dashboard-moi, api-moi) CÒN CHẠY và có thể đang phục vụ khách — đừng xoá; sửa rồi deploy lại."
  else
    echo "   no complete previous release (source + images) to roll back to. Stack left up for inspection."
  fi
  exit 1
fi

# Bản chính đã là bản mới và khoẻ — đưa khách về, xoá bản tạm. Không về được thì vẫn
# ghi mốc bên dưới (prod ĐÃ là bản mới, thiếu mốc là lần sau lùi nhầm bản) rồi mới báo lỗi.
if [ "$KHACH_O_TAM" = "1" ] && xl_ve_ban_chinh "$REPO"; then KHACH_O_TAM=0; fi

printf 'source=%s\nenv=%s\n' "$RELEASE_SOURCE" "$ENV_FILE" > "${ACTIVE_STATE_FILE}.tmp"
mv "${ACTIVE_STATE_FILE}.tmp" "$ACTIVE_STATE_FILE"
echo "==> [6/6] deployment verified at $(git rev-parse HEAD)"

# DỌN BỘ NHỚ TẠM CỦA TRÌNH DỰNG ẢNH — sau khi đã xác minh xong, không sớm hơn.
#
# Mỗi lần deploy là một lần `compose build`, và Docker giữ lại mọi lớp trung
# gian của mọi lần dựng. Ngày 08/08/2026 đo trên VPS: 408 mục, **30,03 GB**,
# không mục nào đang dùng — chiếm 30 trong 33 GB đã dùng của cả ổ đĩa. Đĩa còn
# 15 GB và đang tiến đều tới 0, mà không có gì cảnh báo: `df` không biết phân
# biệt "dữ liệu bệnh nhân" với "rác của lần dựng tuần trước".
#
# Đặt SAU bước xác minh, vì nếu đứng trước thì lần rollback ngay sau đó phải
# dựng lại từ đầu — đúng lúc đang hỏng và đang vội.
#
# `|| true`: dọn rác thất bại không phải lý do để gọi một bản deploy đã chạy
# tốt là hỏng.
truoc=$(docker system df --format '{{.Type}}|{{.Size}}' 2>/dev/null | awk -F'|' '/^Build/{print $2}')
# GIỮ 7 NGÀY (28/09/2026): mốc 24h làm deploy hôm sau dựng lại từ đầu (npm ci,
# next build, cài gói Python) — deploy mất ~3 phút thay vì ~1 phút. Đĩa VPS còn
# dưới 8 GB thì dọn sạch như cũ: đầy đĩa tệ hơn deploy chậm.
con_gb=$(df -Pk / | awk 'NR==2{print int($4/1048576)}')
if [ "${con_gb:-0}" -lt 8 ]; then
    docker builder prune -af >/dev/null 2>&1 || true
else
    docker builder prune -af --filter 'until=168h' >/dev/null 2>&1 || true
fi
echo "==> dọn bộ nhớ tạm của trình dựng (trước: ${truoc:-?}); đĩa còn: $(df -h / | awk 'NR==2{print $4}')"
# ── GHI MỐC "VỪA CÓ AI ĐỔI GÌ KHÔNG" ─────────────────────────────────────────
#
# Câu hỏi ĐẦU TIÊN khi có sự cố là "trước lúc hỏng vừa có thay đổi gì". Trước
# bản này màn Ops không trả lời được: script biết RELEASE_SHA nhưng không nói
# cho ai, và người trực phải ssh vào máy rồi `git log` — đúng lúc đang vội.
#
# Giữ CẢ LỊCH SỬ, không chỉ lần cuối. "10:31 deploy, 10:34 lỗi tăng" chỉ đọc
# được khi còn nhìn thấy mốc 10:31; giữ mỗi lần cuối thì lần deploy sau xoá mất
# bằng chứng của lần trước. Cắt ở 20 dòng — đủ vài tuần, và không để một tệp
# trạng thái lớn dần mãi trên ổ đĩa máy chủ.
if [ -d "$OPS_DIR_DA_GIAI" ]; then
  LUC_DEPLOY="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  # Cắt còn tối đa $1 BYTE mà không cắt đôi một chữ có dấu. `cut -c` trên Linux
  # không có locale UTF-8 cắt theo byte: nửa chữ "ẩ" làm tệp UTF-8 hỏng, màn Ops
  # (read_text utf-8) mất cả mốc lẫn lịch sử. Không dựa vào locale của máy: cắt
  # byte, rồi gọt tối đa 3 byte cuối tới khi iconv thấy hợp lệ. Trần byte ≤ trần
  # ký tự của trường subject (200, DeploySnapshot) nên luôn lọt.
  cat_utf8() {
    (
      export LC_ALL=C
      local s i=0
      s="$(cut -b "1-$1")"
      while [ "$i" -lt 3 ] && ! printf '%s' "$s" | iconv -f UTF-8 -t UTF-8 >/dev/null 2>&1; do
        s="${s%?}"
        i=$(( i + 1 ))
      done
      printf '%s' "$s"
    )
  }
  # Lý do deploy khẩn trong giờ khám (nếu có) đứng đầu, để màn Ops thấy ngay.
  CHU_THICH="$( { printf '%s' "$DEPLOY_KHAN_GHI$CHAN_DE_GHI"; git log -1 --format=%s; } | tr -d '"\\' | cat_utf8 190)"
  printf '%s\n' \
    '{' \
    '  "format_version": 1,' \
    "  \"deployed_at\": \"${LUC_DEPLOY}\"," \
    "  \"sha\": \"${RELEASE_SHA}\"," \
    "  \"environment\": \"${APP_ENV_VALUE}\"," \
    "  \"image_tag\": \"${TAG}\"," \
    "  \"subject\": \"${CHU_THICH}\"" \
    '}' > "${OPS_DIR_DA_GIAI}/deploy-status.json.tmp" \
    && mv "${OPS_DIR_DA_GIAI}/deploy-status.json.tmp" \
          "${OPS_DIR_DA_GIAI}/deploy-status.json" \
    && chmod 600 "${OPS_DIR_DA_GIAI}/deploy-status.json"

  LICH_SU="${OPS_DIR_DA_GIAI}/deploy-history.jsonl"
  printf '{"deployed_at":"%s","sha":"%s","image_tag":"%s","subject":"%s"}\n' \
    "$LUC_DEPLOY" "$RELEASE_SHA" "$TAG" "$CHU_THICH" >> "$LICH_SU"
  tail -n 20 "$LICH_SU" > "${LICH_SU}.tmp" && mv "${LICH_SU}.tmp" "$LICH_SU"
  chmod 600 "$LICH_SU" 2>/dev/null || true
  echo "==> mốc deploy ghi vào ${OPS_DIR_DA_GIAI}/deploy-status.json"
fi

if [ "$KHACH_O_TAM" = "1" ]; then
  xl_loi "bản mới ĐÃ chạy và đã ghi mốc, nhưng khách còn ở bản tạm. Đừng xoá dashboard-moi / api-moi; kiểm Caddy rồi deploy lại."
  exit 6
fi
echo "==> deploy ($ENVN) complete."
