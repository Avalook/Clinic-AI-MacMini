#!/usr/bin/env bash
# CI CHẠY TRÊN MÁY — y hệt .github/workflows/ci.yml, không cần GitHub Actions.
#
# Tuyền 25/09/2026: "mình tự CI trên máy được không, không phụ thuộc github nữa".
# Hôm ấy GitHub từ chối chạy job ("recent account payments have failed"), còn
# repo private gói miễn phí không có luật bắt buộc CI trên `main` — nên cổng
# thật là: chạy lệnh này xanh rồi mới merge / deploy.
#
#   ./scripts/ci-may.sh                # 5 job, ảnh Docker bỏ qua (xem --anh)
#   ./scripts/ci-may.sh --anh          # + dựng ảnh linux/amd64 như CI (chậm trên Mac ARM)
#   ./scripts/ci-may.sh --bao-github   # gửi kết quả lên PR: commit status "ci-may/<job>"
#   ./scripts/ci-may.sh --sach         # npm ci lại từ đầu (như CI) thay vì dùng node_modules có sẵn
#
# Log từng job: .ci-may/<job>.log. Thoát 0 chỉ khi MỌI job xanh.
#
# KHÁC CI Ở ĐÂU (cố ý, nói thẳng):
#   * Chạy trên CÂY LÀM VIỆC, không phải bản commit sạch → có file chưa commit thì
#     cảnh báo, và KHÔNG gửi status lên GitHub (status gắn với commit).
#   * portability: không khởi động thử ảnh (Docker Desktop trên Mac không có
#     `--network host` như Linux). Deploy lên VPS dựng + khởi động ảnh amd64 thật
#     và có health check — đó là bước chứng minh ảnh chạy được.
#   * DB thử dùng container riêng theo LÀN, không đụng DB test hằng ngày (:55600)
#     và KHÔNG BAO GIỜ đụng :55433. Cổng đổi được: CI_MAY_CONG_TEST / CI_MAY_CONG_DB
#     (30/09: container test của phiên Codex chiếm :55531 → job migration hỏng).
#   * HAI LÀN trên cả máy (Tuyền 08/12/2026: 3–4 phiên song song xếp hàng ~24′).
#     Mỗi làn một khoá + container + cổng riêng, nên hai phiên không giẫm nhau:
#       làn 1: khoá ci-may.khoa      · ci_may_test :55530 · ci_may_db :55531
#       làn 2: khoá ci-may-lan2.khoa · ci_may_test_lan2 :55540 · ci_may_db_lan2 :55541
#     Làn 1 giữ ĐÚNG tên cũ để bản ci-may.sh cũ (nhánh chưa rebase) vẫn loại trừ
#     được với nó. Khoá nằm ở thư mục git CHUNG của mọi worktree. Hết làn trống thì
#     CHỜ (mỗi 15s) tới CI_MAY_CHO_TOI_DA giây (mặc định 2700) rồi mới thoát 3.
#     Không mở làn 3: máy 12 nhân, 1 lượt đã đẩy tải lên ~12 (đo 08/12).
#     CI_MAY_SO_LAN=1 = một làn như cũ.

set -uo pipefail

# Cây được kiểm = cây git của THƯ MỤC ĐANG ĐỨNG (không phải nơi để script), để
# phiên khác gọi được bản script mới từ worktree khác mà vẫn kiểm cây của mình.
REPO="$(git rev-parse --show-toplevel 2>/dev/null || (cd "$(dirname "$0")/.." && pwd))"
cd "$REPO" || exit 2
LOG="$REPO/.ci-may"
mkdir -p "$LOG"

ANH=0
BAO=0
SACH=0
for a in "$@"; do
  case "$a" in
    --anh) ANH=1 ;;
    --bao-github) BAO=1 ;;
    --sach) SACH=1 ;;
    *) echo "Không hiểu tham số: $a" >&2; exit 2 ;;
  esac
done

# Giá trị GIẢ của DB thử / bản build thử — viết dạng `${…:-…}` để chốt bí mật
# trước commit (scripts/git-hooks/pre-commit) hiểu là tham chiếu, không phải bí mật.
MK_DB_THU="${CI_MAY_MK_DB:-postgres}"
KHOA_ANON_GIA="${CI_MAY_KHOA_ANON:-dummy-anon-key-for-build}"
SO_LAN="${CI_MAY_SO_LAN:-2}"
CHO_TOI_DA="${CI_MAY_CHO_TOI_DA:-2700}"
GIT_CHUNG="$(git rev-parse --path-format=absolute --git-common-dir)"

khoa_lan() { [ "$1" = 1 ] && echo "$GIT_CHUNG/ci-may.khoa" || echo "$GIT_CHUNG/ci-may-lan$1.khoa"; }

# Lấy làn trống đầu tiên; khoá của phiên đã chết thì lấy lại. Thư mục khoá vừa
# tạo (< 30s) mà chưa có pid = phiên khác đang ghi pid dở — coi là bận.
lay_lan() {
  local i k giu tuoi
  for i in $(seq 1 "$SO_LAN"); do
    k="$(khoa_lan "$i")"
    if mkdir "$k" 2>/dev/null; then LAN=$i; KHOA_CHAY=$k; return 0; fi
    giu="$(cat "$k/pid" 2>/dev/null || true)"
    if [ -n "$giu" ] && kill -0 "$giu" 2>/dev/null; then continue; fi
    tuoi=$(( $(date +%s) - $(stat -f %m "$k" 2>/dev/null || stat -c %Y "$k" 2>/dev/null || echo 0) ))
    if [ -z "$giu" ] && [ "$tuoi" -lt 30 ]; then continue; fi
    echo "Khoá làn $i bỏ lại từ phiên đã chết (pid ${giu:-?}) — lấy lại."
    rm -rf "$k"
    if mkdir "$k" 2>/dev/null; then LAN=$i; KHOA_CHAY=$k; return 0; fi
  done
  return 1
}

CHO_TU=$(date +%s)
DA_BAO_CHO=0
until lay_lan; do
  if [ "$DA_BAO_CHO" = 0 ]; then
    echo "Cả $SO_LAN làn ci-may đang bận — xếp hàng chờ (tối đa ${CHO_TOI_DA}s):"
    for i in $(seq 1 "$SO_LAN"); do
      k="$(khoa_lan "$i")"
      echo "  làn $i: pid $(cat "$k/pid" 2>/dev/null || echo ?) · $(cat "$k/noi" 2>/dev/null || echo ?)"
    done
    DA_BAO_CHO=1
  fi
  if [ $(( $(date +%s) - CHO_TU )) -ge "$CHO_TOI_DA" ]; then
    echo "Chờ quá ${CHO_TOI_DA}s vẫn chưa có làn trống — bỏ." >&2
    exit 3
  fi
  sleep 15
done
echo $$ >"$KHOA_CHAY/pid"
echo "$REPO" >"$KHOA_CHAY/noi"
trap 'rm -rf "$KHOA_CHAY"' EXIT

if [ "$LAN" = 1 ]; then HAU=""; else HAU="_lan$LAN"; fi
CT_TEST="ci_may_test$HAU"
CT_DB="ci_may_db$HAU"
CONG_TEST="${CI_MAY_CONG_TEST:-$((55530 + 10 * (LAN - 1)))}"
CONG_DB="${CI_MAY_CONG_DB:-$((55531 + 10 * (LAN - 1)))}"
[ "$DA_BAO_CHO" = 1 ] && echo "Đã có làn trống sau $(( $(date +%s) - CHO_TU ))s."
echo "ci-may làn $LAN · $CT_TEST :$CONG_TEST · $CT_DB :$CONG_DB"

VENV="$REPO/.venv/bin"
[ -x "$VENV/pytest" ] || { echo "Thiếu .venv — chạy: poetry install --no-root --with dev" >&2; exit 2; }
command -v docker >/dev/null || { echo "Thiếu docker" >&2; exit 2; }
command -v psql >/dev/null || { echo "Thiếu psql (brew install libpq)" >&2; exit 2; }

BAN="$(git rev-parse HEAD)"
BAN_NGAN="$(git rev-parse --short HEAD)"
BAN_BAN=0
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  BAN_BAN=1
  echo "⚠️  Có thay đổi CHƯA commit — kết quả là của cây làm việc, không phải $BAN_NGAN."
fi

# ── Các job ─────────────────────────────────────────────────────────────────

job_backend() {
  set -e
  "$VENV/ruff" check src/
  "$VENV/ruff" format --check src/
  "$VENV/mypy" src/
  python3 scripts/tests/tenant-scope-audit.py --check
  # docs/BAN-DO-CODE.md sinh từ code (~2 giây): lệch = đổi màn/route/router mà
  # quên chạy `python3 scripts/ban-do-code.py`.
  python3 scripts/ban-do-code.py --kiem
  # Thước đo RATCHET "chỉ được giảm" (~3s, không cần DB): tệp dài, McCabe, `if` theo
  # vai, tên hàm trùng, cửa thiếu response_model. Cùng kiểm này nằm trong pytest
  # (test_thuoc_do_ratchet.py); chạy ở đây để đỏ sớm, trước khi dựng DB.
  "$VENV/python" scripts/thuoc-do.py --kiem  # đúng ruff của .venv (bản ghim), như pytest
  DB_CONTAINER="$CT_TEST" DB_PORT="$CONG_TEST" ./scripts/tests/dung-db-kiem.sh
  # PYTEST SONG SONG (28/09/2026): trước chạy tuần tự trên 1 nhân (~250–700s,
  # nhân ấy chỉ bận ~30% — còn lại chờ database). Mỗi worker một DATABASE nhân
  # bản từ DB thử ĐÃ áp migration, trong CÙNG container (không dựng thêm
  # container — 23/09 dựng 26 container mất 2 giờ). `--dist loadfile`: mỗi tệp
  # test nằm trọn trong một worker, giữ thứ tự trong tệp. CI_MAY_PYTEST_N=1 =
  # chạy tuần tự như cũ.
  local n="${CI_MAY_PYTEST_N:-6}"
  local song_song=()
  if [ "$n" -gt 1 ]; then
    "$VENV/python" -c "import xdist" 2>/dev/null \
      || "$VENV/pip" install -q "pytest-xdist==3.6.1"
    for i in $(seq 0 $((n - 1))); do
      # Chạy từ template1: nguồn nhân bản (postgres) không được có phiên nào mở.
      docker exec "$CT_TEST" psql -U postgres -d template1 -q \
        -c "DROP DATABASE IF EXISTS ci_gw$i" \
        -c "CREATE DATABASE ci_gw$i TEMPLATE postgres" >/dev/null
    done
    song_song=(-n "$n" --dist loadfile)
  fi
  ANTHROPIC_API_KEY="" CI_MAY_DB_THEO_WORKER=1 \
    DATABASE_URL_TEST="postgresql://postgres:${MK_DB_THU}@127.0.0.1:${CONG_TEST}/postgres" \
    "$VENV/pytest" src/tests/ -q --tb=short -p no:cacheprovider ${song_song[@]+"${song_song[@]}"} \
    -m "not integration" --ignore=src/tests/integration \
    --cov=clinicai --cov-report=term --cov-fail-under=80
}

job_frontend() {
  set -e
  cd src/dashboard
  export NEXT_PUBLIC_SUPABASE_URL=https://example.supabase.co
  export NEXT_PUBLIC_SUPABASE_ANON_KEY="${KHOA_ANON_GIA}"
  export SKIP_ENV_VALIDATION=1 NEXT_TELEMETRY_DISABLED=1 PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
  if [ "$SACH" = 1 ] || [ ! -d node_modules ]; then npm ci; fi
  # `.next/types` do `next dev/build` sinh, trỏ tới trang của nhánh TRƯỚC khi đổi
  # nhánh → tsc đỏ giả (03/11, LẶP 03/12). Không phải mã nguồn — xoá trước khi kiểm.
  rm -rf .next/types .next/dev/types
  ./node_modules/.bin/tsc --noEmit
  npm run lint -- --max-warnings=0
  for t in audit ops boundary roster luu-nhap khung gio-ca bo-nho nhip hanh-trinh sua-mau phieu-kham thanh-ngay o-so clinical-sync tu-luu lam-them so-trang xuat-bang; do
    npm run "test:$t"
  done
  # Dựng vào `.next` của CÂY NÀY (như CI). Đang chạy `next dev` ở chính cây
  # này thì tắt nó trước — hai tiến trình cùng ghi `.next`.
  npm run build
}

job_infra() {
  set -e
  ./scripts/tests/test-infra-safety.sh
}

job_portability() {
  set -e
  if grep -rnE '(/Users/|/home/[a-z]+/)' \
       docker-compose.yml Dockerfile.api src/dashboard/Dockerfile.dashboard \
       .env.example .env.prod.example .env.staging.example \
     | grep -v '^\S*: *#'; then
    echo "LỖI: đường dẫn riêng của một máy trong cấu hình đã commit (ADR-0013)"
    return 1
  fi
  for example in .env.prod.example .env.staging.example; do
    echo "-- $example"
    CLINIC_ENV_FILE="$example" docker compose --env-file "$example" config >/dev/null
  done
  if [ "$ANH" = 1 ]; then
    docker buildx build --platform linux/amd64 -f Dockerfile.api -t clinicai-api:ci --load .
    docker buildx build --platform linux/amd64 -f src/dashboard/Dockerfile.dashboard \
      --build-arg NEXT_PUBLIC_SUPABASE_URL=https://example.supabase.co \
      --build-arg NEXT_PUBLIC_SUPABASE_ANON_KEY="${KHOA_ANON_GIA}" \
      -t clinicai-dashboard:ci --load src/dashboard
    for image in clinicai-api:ci clinicai-dashboard:ci; do
      arch=$(docker image inspect "$image" --format '{{.Architecture}}')
      echo "$image -> $arch"
      [ "$arch" = "amd64" ]
    done
  else
    echo "(bỏ qua dựng ảnh amd64 — thêm --anh để dựng; deploy VPS dựng thật)"
  fi
}

job_database() {
  set -e
  if grep -nE '^\\(un)?restrict|FROM stdin' supabase/migrations/*.sql supabase/seed.sql; then
    echo "LỖI: cú pháp chỉ psql hiểu — Supabase CLI không chạy được"
    return 1
  fi
  docker rm -fv "$CT_DB" >/dev/null 2>&1 || true
  docker run -d --name "$CT_DB" -e POSTGRES_PASSWORD="${MK_DB_THU}" -p "127.0.0.1:${CONG_DB}:5432" \
    postgres:17 >/dev/null
  trap "docker rm -fv '$CT_DB' >/dev/null 2>&1 || true" EXIT
  for _ in $(seq 1 60); do
    docker exec "$CT_DB" pg_isready -U postgres >/dev/null 2>&1 && break
    sleep 1
  done
  sleep 2
  export PGPASSWORD="${MK_DB_THU}"
  P="psql -q -v ON_ERROR_STOP=1 -h 127.0.0.1 -p "$CONG_DB" -U postgres -d postgres"
  $P -f supabase/tests/bootstrap_plain_postgres.sql
  for m in supabase/migrations/*.sql; do echo "-- $m"; $P -f "$m"; done
  echo "== chạy lại migration từ 20260730"
  for m in supabase/migrations/*.sql; do
    v="$(basename "$m" | cut -d_ -f1)"
    [ "$v" \< "20260730000000" ] && continue
    $P -f "$m"
  done
  echo "== kiểm lược đồ"
  for t in supabase/tests/*.sql; do
    [ "$(basename "$t")" = bootstrap_plain_postgres.sql ] && continue
    echo "-- $t"
    $P -f "$t"
  done
}

# ── Chạy song song, gom kết quả ─────────────────────────────────────────────

JOBS="backend frontend infra portability database"
BAT_DAU=$(date +%s)
PIDS=""
for j in $JOBS; do
  rm -f "$LOG/$j.rc" "$LOG/$j.giay"
  (
    s=$(date +%s)
    # Vỏ con riêng: `set -e` trong job chỉ thoát job, vẫn ghi được mã kết quả.
    ( "job_$j" ) >"$LOG/$j.log" 2>&1
    echo $? >"$LOG/$j.rc"
    echo "$(( $(date +%s) - s ))" >"$LOG/$j.giay"
  ) &
  PIDS="$PIDS $!"
done
# shellcheck disable=SC2086
wait $PIDS

kq() { [ "$(cat "$LOG/$1.rc" 2>/dev/null)" = 0 ] && echo success || echo failure; }
giay() { cat "$LOG/$1.giay" 2>/dev/null || echo "?"; }

echo
echo "CI trên máy · làn $LAN · $BAN_NGAN$([ "$BAN_BAN" = 1 ] && echo ' (+ thay đổi chưa commit)') · $(( $(date +%s) - BAT_DAU ))s"
DO=0
for j in $JOBS; do
  if [ "$(kq "$j")" = success ]; then dau="✅"; else dau="❌"; DO=1; fi
  printf '  %s %-12s %4ss   .ci-may/%s.log\n' "$dau" "$j" "$(giay "$j")" "$j"
done
for j in $JOBS; do
  if [ "$(kq "$j")" != success ]; then
    echo
    echo "── $j (20 dòng cuối) ──"
    tail -20 "$LOG/$j.log"
  fi
done

if [ "$BAO" = 1 ]; then
  if [ "$BAN_BAN" = 1 ]; then
    echo "Không gửi status: còn thay đổi chưa commit."
  elif [ -z "$(git branch -r --contains "$BAN" 2>/dev/null)" ]; then
    echo "Không gửi status: $BAN_NGAN chưa đẩy lên GitHub (git push trước)."
  else
    for j in $JOBS; do
      gh api "repos/{owner}/{repo}/statuses/$BAN" -f state="$(kq "$j")" \
        -f context="ci-may/$j" -f description="CI trên máy — $(giay "$j")s" >/dev/null \
        && echo "  đã gửi ci-may/$j = $(kq "$j")"
    done
  fi
fi
exit $DO
