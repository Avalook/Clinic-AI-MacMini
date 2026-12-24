#!/bin/bash
# Deterministic smoke tests for the destructive infrastructure scripts.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TMP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/clinicai-infra-test.XXXXXX")"
trap 'rm -rf "$TMP_ROOT"' EXIT

FAKE_BIN="$TMP_ROOT/bin"
TEST_HOME="$TMP_ROOT/home"
TEST_ENV="$TMP_ROOT/test.env"
mkdir -p "$FAKE_BIN" "$TEST_HOME"
printf '%s\n' \
  'APP_ENV=test' \
  'DATABASE_URL=postgresql://test%2Ber:s%40cret@db.example.test:6543/clinic%5Ftest?sslmode=require' > "$TEST_ENV"

# Đồng hồ giả cho khoá giờ khám (scripts/lib/gio-kham.sh đọc `date -u '+%u %H'`).
# Mặc định thứ 3 03h UTC = 10h sáng thứ 3 giờ VN — NGOÀI giờ khám, để mọi bài
# deploy khác không xanh/đỏ theo giờ máy chạy test. FAKE_DATE_UTC="<thứ> <giờ>"
# giả một lúc khác. Mọi định dạng khác chuyển cho `date` thật.
cat > "$FAKE_BIN/date" <<'DATE'
#!/bin/bash
if [ "$*" = "-u +%u %H" ]; then echo "${FAKE_DATE_UTC:-2 03}"; exit 0; fi
exec /bin/date "$@"
DATE
chmod +x "$FAKE_BIN/date"

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

# `stat` has two incompatible dialects, and the naive BSD-first form does not
# merely fail on Linux — it answers wrongly. GNU's -f is --file-system, so
# `stat -f '%Lp' path` treats the format as a second FILE: it errors on that
# one, prints the filesystem block for path, and exits 1. The `||` fallback
# then appends the real mode, and the caller compares a six-line dump against
# "600". Ask GNU first instead: BSD stat has no -c at all, so it rejects the
# option outright and prints nothing before the fallback runs.
file_mode() {
  stat -c '%a' "$1" 2>/dev/null || stat -f '%Lp' "$1"
}

backup_test_env() {
  local lock_path="${CLINIC_BACKUP_LOCK:-$TMP_ROOT/backup.lock}"
  HOME="$TEST_HOME" \
    PATH="$FAKE_BIN:/usr/bin:/bin" \
    PG_DUMP_BIN="$FAKE_BIN/pg_dump" \
    BACKUP_MIN_ARCHIVE_BYTES=1 \
    BACKUP_ENV_FILE="$TEST_ENV" \
    CLINIC_BACKUP_LOCK="$lock_path" \
    FAKE_PG_DUMP_ONCE="${FAKE_PG_DUMP_ONCE:-}" \
    FAKE_PG_DUMP_STARTED="${FAKE_PG_DUMP_STARTED:-}" \
    FAKE_PG_DUMP_RELEASE="${FAKE_PG_DUMP_RELEASE:-}" \
    "$ROOT/scripts/backup-db.sh"
}

make_pg_dump() {
  local mode="$1"
  if [ "$mode" = "fail" ]; then
    printf '%s\n' '#!/bin/bash' 'exit 42' > "$FAKE_BIN/pg_dump"
  elif [ "$mode" = "slow" ]; then
    cat > "$FAKE_BIN/pg_dump" <<'PG_DUMP'
#!/bin/bash
set -eu
if [ "${1:-}" = "--version" ]; then
  echo "pg_dump (PostgreSQL) test"
  exit 0
fi
for arg in "$@"; do
  if [ "$arg" = "--table=auth.users" ]; then
    echo "COPY auth.users (instance_id, id, aud) FROM stdin;"
    printf '%s\t%s\t%s\n' "00000000-0000-0000-0000-000000000000" \
      "cf7ad02d-9788-4dfe-9296-9b0ea52c8a54" "authenticated"
    echo "\\."
    exit 0
  fi
done
if mkdir "${FAKE_PG_DUMP_ONCE:?}" 2>/dev/null; then
  touch "${FAKE_PG_DUMP_STARTED:?}"
  for _ in $(seq 1 200); do
    [ -f "${FAKE_PG_DUMP_RELEASE:?}" ] && break
    sleep 0.05
  done
  [ -f "$FAKE_PG_DUMP_RELEASE" ] || exit 91
fi
echo "-- PostgreSQL database dump"
# Same preamble as the `ok` fake: every archive this suite publishes has to look
# like a real pg_dump, or a later assertion picks the odd one out and fails for
# a reason that has nothing to do with what it is testing.
echo "SELECT pg_catalog.set_config('search_path', '', false);"
echo "CREATE SCHEMA public;"
echo "CREATE TABLE public.patient (id uuid);"
echo "CREATE TABLE public.appointment (id uuid);"
echo "-- PostgreSQL database dump complete"
PG_DUMP
  elif [ "$mode" = "incomplete" ]; then
    printf '%s\n' \
      '#!/bin/bash' \
      '[ "${PGHOST:-}" = "db.example.test" ] || exit 81' \
      '[ "${PGPORT:-}" = "6543" ] || exit 82' \
      '[ "${PGUSER:-}" = "test+er" ] || exit 83' \
      '[ "${PGPASSWORD:-}" = "s@cret" ] || exit 84' \
      '[ "${PGDATABASE:-}" = "clinic_test" ] || exit 85' \
      '[ "${PGSSLMODE:-}" = "require" ] || exit 86' \
      '[[ "$*" != *"cret"* ]] || exit 87' \
      '# The auth companion is a second invocation with --table=auth.users.' \
      '# Model it, or the fake answers the auth dump with a public one.' \
      'for arg in "$@"; do' \
      '  if [ "$arg" = "--table=auth.users" ]; then' \
      '    echo "COPY auth.users (instance_id, id, aud) FROM stdin;"' \
      '    echo "00000000-0000-0000-0000-000000000000\tcf7ad02d-9788-4dfe-9296-9b0ea52c8a54\tauthenticated"' \
      '    echo "\\\\."' \
      '    exit 0' \
      '  fi' \
      'done' \
      'echo "-- PostgreSQL database dump"' \
      'echo "CREATE TABLE public.patient (id uuid);"' \
      'echo "-- PostgreSQL database dump complete"' > "$FAKE_BIN/pg_dump"
  else
    printf '%s\n' \
      '#!/bin/bash' \
      '# The auth companion is a second invocation with --table=auth.users.' \
      '# Model it, or the fake answers the auth dump with a public one.' \
      'for arg in "$@"; do' \
      '  if [ "$arg" = "--table=auth.users" ]; then' \
      '    echo "COPY auth.users (instance_id, id, aud) FROM stdin;"' \
      '    echo "00000000-0000-0000-0000-000000000000\tcf7ad02d-9788-4dfe-9296-9b0ea52c8a54\tauthenticated"' \
      '    echo "\\\\."' \
      '    exit 0' \
      '  fi' \
      'done' \
      'echo "-- PostgreSQL database dump"' \
      'echo "SELECT pg_catalog.set_config('\''search_path'\'', '\'''\'', false);"' \
      'echo "CREATE SCHEMA public;"' \
      'echo "CREATE TABLE public.patient (id uuid);"' \
      'echo "CREATE TABLE public.appointment (id uuid);"' \
      'echo "-- PostgreSQL database dump complete"' > "$FAKE_BIN/pg_dump"
  fi
  chmod +x "$FAKE_BIN/pg_dump"
  [ "$mode" != "fail" ] || return 0
  # Lần gọi cho tệp `_he_thong` (sổ migration + app_private): một chỗ cho mọi chế
  # độ giả ở trên. FAKE_HE_THONG=hong|cut|thieu để thử từng kiểu hỏng.
  mv "$FAKE_BIN/pg_dump" "$FAKE_BIN/pg_dump.goc"
  cat > "$FAKE_BIN/pg_dump" <<'PG_DUMP'
#!/bin/bash
case " $* " in *" --schema=app_private "*) : ;; *) exec "$0.goc" "$@" ;; esac
echo "-- PostgreSQL database dump"
echo "CREATE SCHEMA supabase_migrations;"
echo "COPY supabase_migrations.schema_migrations (version, name, statements) FROM stdin;"
printf '20260101000000\tmot\t\\N\n20260102000000\thai\t\\N\n'
[ "${FAKE_HE_THONG:-}" != "hong" ] || exit 42
[ "${FAKE_HE_THONG:-}" != "cut" ] || exit 0
echo '\.'
[ "${FAKE_HE_THONG:-}" = "thieu" ] || echo "CREATE TABLE app_private.pharmacy_inventory_request (id uuid);"
echo "-- PostgreSQL database dump complete"
PG_DUMP
  chmod +x "$FAKE_BIN/pg_dump"
}

test_backup_rejects_structurally_incomplete_dump() {
  make_pg_dump incomplete
  if backup_test_env; then
    fail "backup accepted a dump missing a required core table"
  fi
  if find "$TEST_HOME/backups/clinicai" -name '*.sql.gz' -type f 2>/dev/null | grep -q .; then
    fail "backup published a structurally incomplete archive"
  fi
}

make_psql() {
  cat > "$FAKE_BIN/psql" <<'PSQL'
#!/bin/bash
set -eu
args="$*"
[ "${PGHOST:-}" = "db.example.test" ] || exit 81
[ "${PGPORT:-}" = "6543" ] || exit 82
[ "${PGUSER:-}" = "test+er" ] || exit 83
[ "${PGPASSWORD:-}" = "s@cret" ] || exit 84
[ "${PGDATABASE:-}" = "clinic_test" ] || exit 85
[ "${PGSSLMODE:-}" = "require" ] || exit 86
[[ "$args" != *"cret"* ]] || exit 87
if [[ "$args" == *"current_database()"* ]]; then
  echo "clinic_test"
elif [[ "$args" == *"FROM pg_tables"* ]]; then
  echo "0"
elif [[ "$args" == *"FROM pg_namespace"* ]]; then
  echo "${FAKE_CO_SAN_HE_THONG:-0}"
elif [[ "$args" == *"to_regclass('public.patient')"* ]]; then
  printf 'patient|appointment\n'
else
  cat > "${FAKE_PSQL_STDIN:?}"
  [ "${FAKE_PSQL_FAIL:-0}" != "1" ] || exit 9
fi
PSQL
  chmod +x "$FAKE_BIN/psql"
}

test_backup_rejects_failed_dump() {
  make_pg_dump fail
  if backup_test_env; then
    fail "backup accepted a failed pg_dump"
  fi
  if find "$TEST_HOME/backups/clinicai" -name '*.sql.gz' -type f 2>/dev/null | grep -q .; then
    fail "backup left an archive after pg_dump failure"
  fi
}

test_backup_bo_qua_media_tren_kho_ngoai_may() {
  # Kho media trên Viettel (có MEDIA_MARKER) + không giới hạn dung lượng: đóng
  # tar cả kho về ổ hệ điều hành mỗi đêm là làm đầy ổ database (16/09/2026).
  make_pg_dump ok
  local media_root="$TMP_ROOT/media-viettel"
  mkdir -p "$media_root/test/clinic-1"
  printf 'x' > "$media_root/test/.o-viettel-cfs"
  printf 'VIDEO-GIA' > "$media_root/test/clinic-1/v.mp4"
  local media_env="$TMP_ROOT/media-viettel.env"
  { cat "$TEST_ENV"; echo "MEDIA_DIR=$media_root"; echo "MEDIA_MARKER=.o-viettel-cfs"; } > "$media_env"

  rm -rf "$TEST_HOME/backups/clinicai"
  HOME="$TEST_HOME" PATH="$FAKE_BIN:/usr/bin:/bin" PG_DUMP_BIN="$FAKE_BIN/pg_dump" BACKUP_MIN_ARCHIVE_BYTES=1 BACKUP_ENV_FILE="$media_env" CLINIC_BACKUP_LOCK="$TMP_ROOT/backup-media-viettel.lock" "$ROOT/scripts/backup-db.sh" || fail "backup failed with off-machine media"

  local archive
  archive="$(find "$TEST_HOME/backups/clinicai" -name '*.sql.gz' ! -name '*_auth.sql.gz' ! -name '*_he_thong.sql.gz' -type f | head -1)"
  [ -n "$archive" ] || fail "backup did not create an archive"
  if [ -f "${archive%.sql.gz}_media.tar.gz" ]; then
    fail "backup tarred off-machine media onto the OS disk"
  fi
  grep -qx 'media_artifact=none' "${archive}.manifest" || fail "manifest should say media_artifact=none"
}

test_backup_kem_tep_chua_day_cfs() {
  # 01/10/2026: tải lên ghi vào ổ VPS trước, day-tep đẩy sang CFS sau. Tệp
  # vi_tri='vps' là BẢN DUY NHẤT → phải vào bản sao lưu đêm (tar riêng, có
  # trần). Tệp ĐÃ đẩy (đã có bản CFS) thì không.
  make_pg_dump ok
  local vps_root="$TMP_ROOT/media-vps"
  mkdir -p "$vps_root/test/clinic-1/ket-qua/bn-1" "$vps_root/test/.tam"
  printf 'CHUA-DAY-1' > "$vps_root/test/clinic-1/ket-qua/bn-1/a.jpg"
  printf 'CHUA-DAY-2-DAI-HON' > "$vps_root/test/clinic-1/ket-qua/bn-1/b.pdf"
  printf 'DA-DAY' > "$vps_root/test/clinic-1/ket-qua/bn-1/c.jpg"
  printf 'DANG-NHAN' > "$vps_root/test/.tam/x.part"
  # psql giả: database nói a.jpg + b.pdf chưa đẩy (c.jpg đã đẩy).
  cat > "$FAKE_BIN/psql" <<'PSQL'
#!/bin/bash
printf 'clinic-1/ket-qua/bn-1/a.jpg\t10\n'
printf 'clinic-1/ket-qua/bn-1/b.pdf\t18\n'
PSQL
  chmod +x "$FAKE_BIN/psql"
  local vps_env="$TMP_ROOT/media-vps.env"
  { cat "$TEST_ENV"; echo "MEDIA_LOCAL_DIR=$vps_root"; } > "$vps_env"

  rm -rf "$TEST_HOME/backups/clinicai"
  HOME="$TEST_HOME" PATH="$FAKE_BIN:/usr/bin:/bin" CLINIC_BACKUP_PATH="$FAKE_BIN:/usr/bin:/bin" PG_DUMP_BIN="$FAKE_BIN/pg_dump" BACKUP_MIN_ARCHIVE_BYTES=1 BACKUP_ENV_FILE="$vps_env" CLINIC_BACKUP_LOCK="$TMP_ROOT/backup-vps.lock" "$ROOT/scripts/backup-db.sh" || fail "backup failed with pending VPS files"
  local archive tep
  archive="$(find "$TEST_HOME/backups/clinicai" -name '*.sql.gz' ! -name '*_auth.sql.gz' ! -name '*_he_thong.sql.gz' -type f | head -1)"
  tep="${archive%.sql.gz}_tep-chua-day.tar"
  [ -f "$tep" ] || fail "backup did not archive files still waiting for CFS"
  tar -tf "$tep" | grep -q 'a\.jpg' || fail "pending archive misses a.jpg"
  tar -tf "$tep" | grep -q 'b\.pdf' || fail "pending archive misses b.pdf"
  if tar -tf "$tep" | grep -Eq 'c\.jpg|\.part$'; then
    fail "pending archive took an already-pushed file or an in-flight upload"
  fi
  grep -qx 'tep_chua_day_count=2' "${archive}.manifest" || fail "manifest does not count pending files"
  grep -qx 'tep_chua_day_source=database' "${archive}.manifest" || fail "manifest does not say the list came from the database"

  # Trần: 12 byte → chỉ a.jpg (cũ trước), b.pdf bị bỏ sót + WARNING.
  rm -rf "$TEST_HOME/backups/clinicai"
  HOME="$TEST_HOME" PATH="$FAKE_BIN:/usr/bin:/bin" CLINIC_BACKUP_PATH="$FAKE_BIN:/usr/bin:/bin" PG_DUMP_BIN="$FAKE_BIN/pg_dump" BACKUP_MIN_ARCHIVE_BYTES=1 BACKUP_TEP_CHUA_DAY_MAX_BYTES=12 BACKUP_ENV_FILE="$vps_env" CLINIC_BACKUP_LOCK="$TMP_ROOT/backup-vps.lock" CLINIC_BACKUP_LOG="$TMP_ROOT/backup-vps.log" "$ROOT/scripts/backup-db.sh" || fail "backup failed when pending files exceed the cap"
  archive="$(find "$TEST_HOME/backups/clinicai" -name '*.sql.gz' ! -name '*_auth.sql.gz' ! -name '*_he_thong.sql.gz' -type f | head -1)"
  grep -qx 'tep_chua_day_count=1' "${archive}.manifest" || fail "cap did not limit the pending archive"
  grep -qx 'tep_chua_day_skipped=1' "${archive}.manifest" || fail "manifest does not record files skipped by the cap"
  grep -q 'vượt trần' "$TMP_ROOT/backup-vps.log" || fail "exceeding the cap is not logged as a warning"
  rm -f "$FAKE_BIN/psql"
}

test_backup_includes_media_files() {
  # ẢNH SIÊU ÂM KHÔNG NẰM TRONG pg_dump, và cho tới 08/08/2026 chúng không nằm
  # trong bản sao lưu nào cả — `grep media` trong cả bốn script đều rỗng. Khôi
  # phục xong sẽ ra một phòng khám đủ bệnh án mà mọi phiếu siêu âm trỏ tới tệp
  # không còn tồn tại: image_refs đầy khoá, đĩa trống, không lỗi nào báo.
  make_pg_dump ok
  local media_root="$TMP_ROOT/media-src"
  mkdir -p "$media_root/test/clinic-1/ultrasound/us-1"
  printf 'ANH-SIEU-AM-GIA' > "$media_root/test/clinic-1/ultrasound/us-1/a.jpg"
  # Tệp đang ghi dở phải bị BỎ: media_service ghi .tmp rồi mới đổi tên, và cất
  # lại một tệp hỏng là cất lại đúng thứ nó tránh.
  printf 'GHI-DO' > "$media_root/test/clinic-1/ultrasound/us-1/b.jpg.tmp"

  local media_env="$TMP_ROOT/media.env"
  { cat "$TEST_ENV"; echo "MEDIA_DIR=$media_root"; } > "$media_env"

  rm -rf "$TEST_HOME/backups/clinicai"
  HOME="$TEST_HOME" PATH="$FAKE_BIN:/usr/bin:/bin"     PG_DUMP_BIN="$FAKE_BIN/pg_dump" BACKUP_MIN_ARCHIVE_BYTES=1     BACKUP_ENV_FILE="$media_env"     CLINIC_BACKUP_LOCK="$TMP_ROOT/backup-media.lock"     "$ROOT/scripts/backup-db.sh" || fail "backup failed with media present"

  local archive media
  archive="$(find "$TEST_HOME/backups/clinicai" -name '*.sql.gz' ! -name '*_auth.sql.gz' ! -name '*_he_thong.sql.gz' -type f | head -1)"
  [ -n "$archive" ] || fail "backup did not create an archive"
  media="${archive%.sql.gz}_media.tar.gz"
  [ -f "$media" ] || fail "backup did not create the media artifact"
  gzip -t "$media" || fail "media artifact failed gzip validation"
  tar -tzf "$media" | grep -q 'a\.jpg' || fail "media artifact does not contain the image"
  # `A && fail` LÀ CÁI BẪY dưới `set -e`: khi grep KHÔNG tìm thấy gì (đúng cái
  # ta muốn), câu lệnh trả 1 và bash 5 trên CI giết cả suite ngay đó — trong khi
  # bash 3.2 trên macOS bỏ qua. Chạy được ở máy, đỏ trên CI, và thông báo lỗi
  # nói về một chuyện khác hẳn. Viết thành `if` là hết.
  if tar -tzf "$media" | grep -q '\.tmp$'; then
    fail "media artifact kept a half-written .tmp file"
  fi
  grep -q '^media_sha256=..*' "${archive}.manifest" ||     fail "manifest does not record the media checksum"
  grep -qx 'media_file_count=1' "${archive}.manifest" ||     fail "manifest does not record how many media files were archived"

  # Bản khôi phục phải mở ra đúng tệp ấy — "có tệp tar" chưa phải là "khôi phục được".
  local out="$TMP_ROOT/media-restored"
  mkdir -p "$out"
  tar -C "$out" -xzf "$media"
  [ -f "$out/clinic-1/ultrasound/us-1/a.jpg" ] ||     fail "media artifact does not restore to the original layout"
  grep -q 'ANH-SIEU-AM-GIA' "$out/clinic-1/ultrasound/us-1/a.jpg" ||     fail "restored media file does not match the original bytes"

  # Và người kiểm phải BẮT được khi tệp media bị hỏng — một tar hỏng vẫn là một
  # tệp có mặt trong thư mục, và "có bản sao lưu" là câu đọc từ danh sách tệp.
  printf 'RAC' >> "$media"
  if HOME="$TEST_HOME" PATH="$FAKE_BIN:/usr/bin:/bin"        CLINIC_BACKUP_DIR="$TEST_HOME/backups/clinicai"        "$ROOT/scripts/verify-backup.sh" >/dev/null 2>&1; then
    fail "verifier accepted a corrupted media artifact"
  fi
}

test_backup_creates_verified_archive() {
  make_pg_dump ok
  backup_test_env
  archive="$(find "$TEST_HOME/backups/clinicai" -name '*.sql.gz' ! -name '*_auth.sql.gz' ! -name '*_he_thong.sql.gz' -type f | head -1)"
  [ -n "$archive" ] || fail "backup did not create an archive"
  gzip -t "$archive" || fail "backup archive failed gzip validation"
  gzip -cd "$archive" | grep -q 'PostgreSQL database dump complete' || \
    fail "backup archive does not contain a complete dump marker"
  [ -f "${archive}.manifest" ] || fail "backup did not create a scope/checksum manifest"
  grep -qx 'complete_supabase_dr=false' "${archive}.manifest" || \
    fail "backup manifest incorrectly presents public data as full Supabase DR"
  # The public dump alone cannot be restored: staff.auth_user_id references
  # auth.users. Publishing it without the companion produces an archive that
  # passes every integrity check and still fails a real restore.
  auth_archive="${archive%.sql.gz}_auth.sql.gz"
  [ -f "$auth_archive" ] || fail "backup did not create the auth companion artifact"
  gzip -t "$auth_archive" || fail "auth companion failed gzip validation"
  gzip -cd "$auth_archive" | grep -q 'COPY auth\.users' || \
    fail "auth companion does not contain auth.users"
  grep -qx 'restore_order=auth-then-public' "${archive}.manifest" || \
    fail "manifest does not record the restore order"
  status_file="$TEST_HOME/.clinicai/ops/test/backup-status.json"
  [ -f "$status_file" ] || fail "backup did not publish sanitized Ops metadata"
  grep -q '"verified": true' "$status_file" || fail "Ops backup metadata is not verified"
  if grep -Eq 'DATABASE_URL|archive_path|db\.example|s@cret' "$status_file"; then
    fail "Ops backup metadata leaked a path or secret"
  fi
}

lui_tuoi_phut() {
  python3 -c 'import os,sys,time; t=time.time()-int(sys.argv[2])*60; os.utime(sys.argv[1],(t,t))' "$1" "$2"
}

test_backup_don_theo_phut() {
  # Bản 15 phút giữ 24 giờ trên ổ máy chủ (BACKUP_KEEP_MINUTES=1440). Ổ gốc còn
  # 2,1 GB ngày 23/11/2026 vì `-mtime +2` giữ ~3 ngày × 61 bản.
  make_pg_dump ok
  local dir="$TMP_ROOT/backup-15p" ten f
  local cu="clinicai_test_db_20000101_000000" vua="clinicai_test_db_20000101_010000"
  local chay=(env HOME="$TEST_HOME" PATH="$FAKE_BIN:/usr/bin:/bin" PG_DUMP_BIN="$FAKE_BIN/pg_dump"
    BACKUP_MIN_ARCHIVE_BYTES=1 BACKUP_ENV_FILE="$TEST_ENV" CLINIC_BACKUP_DIR="$dir"
    CLINIC_BACKUP_LOCK="$TMP_ROOT/backup-15p.lock")
  mkdir -p "$dir"
  for ten in "$cu" "$vua"; do
    for f in "$ten.sql.gz" "$ten.sql.gz.manifest" "${ten}_auth.sql.gz" "${ten}_he_thong.sql.gz" "${ten}_tep-chua-day.tar"; do
      printf 'x' > "$dir/$f"
    done
  done
  for f in "$dir/$cu"*; do lui_tuoi_phut "$f" 1500; done
  for f in "$dir/$vua"*; do lui_tuoi_phut "$f" 1380; done

  # Giá trị rác → về luật ngày (7 ngày): không xoá gì.
  "${chay[@]}" BACKUP_KEEP_MINUTES=abc "$ROOT/scripts/backup-db.sh" || fail "backup failed with junk KEEP_MINUTES"
  [ -f "$dir/$cu.sql.gz" ] || fail "junk BACKUP_KEEP_MINUTES must fall back to KEEP_DAYS, not delete"

  "${chay[@]}" BACKUP_KEEP_MINUTES=1440 "$ROOT/scripts/backup-db.sh" || fail "backup failed with KEEP_MINUTES"
  for f in "$cu.sql.gz" "$cu.sql.gz.manifest" "${cu}_auth.sql.gz" "${cu}_he_thong.sql.gz" "${cu}_tep-chua-day.tar"; do
    [ ! -e "$dir/$f" ] || fail "KEEP_MINUTES=1440 left a 25-hour-old file: $f"
  done
  for f in "$vua.sql.gz" "$vua.sql.gz.manifest" "${vua}_auth.sql.gz" "${vua}_he_thong.sql.gz" "${vua}_tep-chua-day.tar"; do
    [ -e "$dir/$f" ] || fail "KEEP_MINUTES=1440 deleted a 23-hour-old file: $f"
  done
  [ "$(find "$dir" -name 'clinicai_test_*.sql.gz' ! -name '*_auth*' ! -name 'clinicai_test_db_2000*' | wc -l | tr -d ' ')" -ge 1 ] || \
    fail "pruning must not remove the archive just published"
  rm -rf "$dir"
}

test_backup_command_preflight_is_explicit() {
  missing_pg_dump="$TMP_ROOT/bin/pg_dump-missing"
  if HOME="$TEST_HOME" PATH="$FAKE_BIN:/usr/bin:/bin" \
    PG_DUMP_BIN="$missing_pg_dump" BACKUP_MIN_ARCHIVE_BYTES=1 \
    BACKUP_ENV_FILE="$TEST_ENV" "$ROOT/scripts/backup-db.sh"; then
    fail "backup ignored an invalid explicit PG_DUMP_BIN"
  fi
  grep -q 'configured pg_dump is not executable' \
    "$TEST_HOME/Library/Logs/clinicai-backup.log" || \
    fail "backup preflight did not report the invalid pg_dump command"

  grep -Fq '/opt/homebrew/opt/libpq/bin' "$ROOT/scripts/backup-db.sh" || \
    fail "backup command PATH does not include Homebrew libpq"
  grep -Fq '/opt/homebrew/opt/postgresql@17/bin' "$ROOT/scripts/backup-db.sh" || \
    fail "backup command PATH does not include Homebrew PostgreSQL 17"
  # (01/10/2026) Bỏ kiểm PATH của LaunchDaemon Mac: sao lưu chạy bằng systemd
  # timer trên VPS, plist đời Mac mini đã gỡ khỏi repo.
}

test_backup_rejects_small_archive_before_publish() {
  local small_home="$TMP_ROOT/small-home"
  mkdir -p "$small_home"
  make_pg_dump ok
  if HOME="$small_home" PATH="$FAKE_BIN:/usr/bin:/bin" \
    PG_DUMP_BIN="$FAKE_BIN/pg_dump" BACKUP_MIN_ARCHIVE_BYTES=999999999 \
    BACKUP_ENV_FILE="$TEST_ENV" "$ROOT/scripts/backup-db.sh"; then
    fail "backup published an archive below the configured minimum size"
  fi
  if find "$small_home/backups/clinicai" -name '*.sql.gz' -type f 2>/dev/null | grep -q .; then
    fail "backup left a published archive after the size preflight failed"
  fi
}

test_backup_verifier_rejects_stale_and_small_artifacts() {
  local archive
  archive="$(find "$TEST_HOME/backups/clinicai" -name '*.sql.gz' ! -name '*_auth.sql.gz' ! -name '*_he_thong.sql.gz' -type f | head -1)"
  [ -n "$archive" ] || fail "no verified archive exists for artifact health tests"

  BACKUP_MIN_ARCHIVE_BYTES=1 BACKUP_MAX_AGE_HOURS=30 \
    "$ROOT/scripts/verify-backup.sh" "$archive" >/dev/null

  if BACKUP_MIN_ARCHIVE_BYTES=999999999 BACKUP_MAX_AGE_HOURS=30 \
    "$ROOT/scripts/verify-backup.sh" "$archive" >/dev/null 2>&1; then
    fail "backup verifier accepted an implausibly small archive"
  fi

  touch -t 200001010000 "$archive"
  if BACKUP_MIN_ARCHIVE_BYTES=1 BACKUP_MAX_AGE_HOURS=1 \
    "$ROOT/scripts/verify-backup.sh" "$archive" >/dev/null 2>&1; then
    fail "backup verifier accepted a stale archive"
  fi
}

test_backup_lock_rejects_a_concurrent_publisher() {
  local lock_dir="$TMP_ROOT/concurrent-backup.lock"
  local once_dir="$TMP_ROOT/pg-dump-once"
  local started_file="$TMP_ROOT/pg-dump-started"
  local release_file="$TMP_ROOT/pg-dump-release"
  local first_output="$TMP_ROOT/backup-first.out"
  local second_output="$TMP_ROOT/backup-second.out"
  local first_pid second_rc archive

  make_pg_dump slow
  CLINIC_BACKUP_LOCK="$lock_dir" \
    FAKE_PG_DUMP_ONCE="$once_dir" \
    FAKE_PG_DUMP_STARTED="$started_file" \
    FAKE_PG_DUMP_RELEASE="$release_file" \
    backup_test_env >"$first_output" 2>&1 &
  first_pid=$!

  for _ in $(seq 1 100); do
    [ -f "$started_file" ] && break
    sleep 0.05
  done
  [ -f "$started_file" ] || {
    touch "$release_file"
    wait "$first_pid" 2>/dev/null || true
    fail "first backup never reached pg_dump"
  }

  second_rc=0
  CLINIC_BACKUP_LOCK="$lock_dir" \
    FAKE_PG_DUMP_ONCE="$once_dir" \
    FAKE_PG_DUMP_STARTED="$started_file" \
    FAKE_PG_DUMP_RELEASE="$release_file" \
    backup_test_env >"$second_output" 2>&1 || second_rc=$?

  touch "$release_file"
  wait "$first_pid" || fail "lock-owning backup failed: $(tail -3 "$first_output" | tr '\n' ' ')"

  [ "$second_rc" -ne 0 ] || \
    fail "backup accepted a second publisher while the first still held the lock"
  [ ! -d "$lock_dir" ] || fail "backup lock was not released after completion"
  grep -q 'another backup is already active' \
    "$TEST_HOME/Library/Logs/clinicai-backup.log" || \
    fail "concurrent backup rejection was not logged"

  archive="$(find "$TEST_HOME/backups/clinicai" -name '*.sql.gz' ! -name '*_auth.sql.gz' ! -name '*_he_thong.sql.gz' \
    -type f | LC_ALL=C sort | tail -1)"
  [ -n "$archive" ] || fail "lock-owning backup did not publish an artifact"
  BACKUP_MIN_ARCHIVE_BYTES=1 BACKUP_MAX_AGE_HOURS=1 \
    "$ROOT/scripts/verify-backup.sh" "$archive" >/dev/null
}

test_restore_is_atomic_and_explicit() {
  make_psql
  archive="$(find "$TEST_HOME/backups/clinicai" -name '*.sql.gz' ! -name '*_auth.sql.gz' ! -name '*_he_thong.sql.gz' -type f | head -1)"
  stdin_capture="$TMP_ROOT/psql-input.sql"

  if printf 'RESTORE TEST\n' | HOME="$TEST_HOME" PATH="$FAKE_BIN:/usr/bin:/bin" \
    FAKE_PSQL_STDIN="$stdin_capture" "$ROOT/scripts/restore-db.sh" "$archive"; then
    fail "restore accepted an implicit target"
  fi

  printf 'RESTORE TEST\n' | HOME="$TEST_HOME" PATH="$FAKE_BIN:/usr/bin:/bin" \
    ALLOW_CUSTOM_RESTORE=1 FAKE_PSQL_STDIN="$stdin_capture" \
    "$ROOT/scripts/restore-db.sh" "$archive" "$TEST_ENV"
  grep -q 'PostgreSQL database dump complete' "$stdin_capture" || \
    fail "restore did not stream the verified dump to psql"
  if grep -qx 'CREATE SCHEMA public;' "$stdin_capture"; then
    fail "restore did not remove pg_dump's conflicting public-schema preamble"
  fi
  grep -Fqx "SELECT pg_catalog.set_config('search_path', 'public, pg_catalog', false);" "$stdin_capture" || \
    fail "restore did not establish the public search path for legacy schema functions"

  if printf 'RESTORE TEST\n' | HOME="$TEST_HOME" PATH="$FAKE_BIN:/usr/bin:/bin" \
    FAKE_PSQL_STDIN="$stdin_capture" FAKE_PSQL_FAIL=1 \
    ALLOW_CUSTOM_RESTORE=1 \
    "$ROOT/scripts/restore-db.sh" "$archive" "$TEST_ENV"; then
    fail "restore ignored a psql failure"
  fi

  cp "${archive}.manifest" "$TMP_ROOT/saved.manifest"
  printf '%s\n' 'archive_sha256=invalid' > "${archive}.manifest"
  if printf 'RESTORE TEST\n' | HOME="$TEST_HOME" PATH="$FAKE_BIN:/usr/bin:/bin" \
    FAKE_PSQL_STDIN="$stdin_capture" \
    ALLOW_CUSTOM_RESTORE=1 \
    "$ROOT/scripts/restore-db.sh" "$archive" "$TEST_ENV" >/dev/null 2>&1; then
    fail "restore accepted a backup with an invalid manifest"
  fi
  mv "$TMP_ROOT/saved.manifest" "${archive}.manifest"

  prod_env="$TMP_ROOT/custom-production.env"
  printf '%s\n' \
    'APP_ENV=production' \
    'DATABASE_URL=postgresql://tester:secret@db.example.test:5432/clinic_test' > "$prod_env"
  if printf 'RESTORE PROD\n' | HOME="$TEST_HOME" PATH="$FAKE_BIN:/usr/bin:/bin" \
    ALLOW_CUSTOM_RESTORE=1 FAKE_PSQL_STDIN="$stdin_capture" \
    "$ROOT/scripts/restore-db.sh" "$archive" "$prod_env" >/dev/null 2>&1; then
    fail "restore allowed a production env path without ALLOW_PROD_RESTORE=1"
  fi
}

test_backup_kem_so_migration_va_app_private() {
  # 24/12/2026: bản sao lưu chỉ có public + auth. Nạp vào database trống xong,
  # apply-pending-migrations.sh tưởng chưa áp migration nào và vỡ ở baseline;
  # nhập kho thuốc hỏng vì không có app_private.
  local dir="$TMP_ROOT/backup-he-thong" ops="$TMP_ROOT/ops-he-thong" kieu tep kem out stdin
  local he_env="$TMP_ROOT/he-thong.env"
  { cat "$TEST_ENV"; echo "OPS_STATUS_DIR=$ops"; } > "$he_env"
  local chay=(env HOME="$TEST_HOME" PATH="$FAKE_BIN:/usr/bin:/bin" PG_DUMP_BIN="$FAKE_BIN/pg_dump"
    BACKUP_MIN_ARCHIVE_BYTES=1 BACKUP_ENV_FILE="$he_env" CLINIC_BACKUP_DIR="$dir"
    CLINIC_BACKUP_LOCK="$TMP_ROOT/backup-he-thong.lock")
  make_pg_dump ok
  make_psql

  # Hỏng ở tệp này (pg_dump lỗi / dump cụt mà vẫn thoát 0 / thiếu app_private) →
  # BẢN CHÍNH VẪN PHẢI CÓ (bệnh án không dựng lại được, sổ migration thì được),
  # không có tệp phụ hay tệp dở, và /ops thấy lần này chưa đạt.
  for kieu in hong cut thieu; do
    "${chay[@]}" FAKE_HE_THONG="$kieu" "$ROOT/scripts/backup-db.sh" || \
      fail "a broken _he_thong dump ($kieu) cost us the main archive"
    tep="$(find "$dir" -name '*.sql.gz' ! -name '*_auth.sql.gz' ! -name '*_he_thong.sql.gz' -type f | head -1)"
    [ -n "$tep" ] && [ -f "$tep.manifest" ] && [ -f "${tep%.sql.gz}_auth.sql.gz" ] || \
      fail "main archive is incomplete after a broken _he_thong dump ($kieu)"
    if find "$dir" \( -name '*_he_thong*' -o -name '*.tmp' \) | grep -q .; then
      fail "a broken _he_thong dump ($kieu) was published or left behind"
    fi
    if grep -q '^he_thong_' "$tep.manifest"; then
      fail "manifest names a _he_thong companion that was not published ($kieu)"
    fi
    grep -q '"verified": false' "$ops/test/backup-status.json" || \
      fail "broken _he_thong dump ($kieu) was not reported to Ops"
    env BACKUP_MIN_ARCHIVE_BYTES=1 "$ROOT/scripts/verify-backup.sh" "$tep" >/dev/null 2>&1 || \
      fail "verifier rejects the main archive after a broken _he_thong dump ($kieu)"
    rm -rf "$dir" "$ops/test/backup-status.json"
  done

  "${chay[@]}" "$ROOT/scripts/backup-db.sh" || fail "backup failed with a good _he_thong dump"
  tep="$(find "$dir" -name '*.sql.gz' ! -name '*_auth.sql.gz' ! -name '*_he_thong.sql.gz' -type f | head -1)"
  kem="${tep%.sql.gz}_he_thong.sql.gz"
  [ -f "$kem" ] || fail "backup did not create the _he_thong companion"
  grep -q '"verified": true' "$ops/test/backup-status.json" || fail "a complete backup was not reported as verified"
  [ "$(file_mode "$kem")" = "600" ] || fail "_he_thong companion is readable by others"
  grep -qx "he_thong_artifact=$(basename "$kem")" "$tep.manifest" || fail "manifest does not name the _he_thong companion"
  grep -qx 'he_thong_so_migration=2' "$tep.manifest" || fail "manifest does not count ledger rows"
  # keo-ve.sh trên Mac chọn *.sql.gz MỚI NHẤT và không biết tên _he_thong.
  if [ "$kem" -nt "$tep" ]; then fail "_he_thong companion is newer than the main archive — keo-ve.sh would check the wrong file"; fi

  local kiem=(env BACKUP_MIN_ARCHIVE_BYTES=1 "$ROOT/scripts/verify-backup.sh" "$tep")
  "${kiem[@]}" >/dev/null || fail "verifier rejected a good backup with the _he_thong companion"

  # Nạp: tệp kèm đi SAU bản public, trong cùng luồng psql (một giao dịch).
  stdin="$TMP_ROOT/he-thong-stdin.sql"; out="$TMP_ROOT/he-thong-out.txt"
  local nap=(env HOME="$TEST_HOME" PATH="$FAKE_BIN:/usr/bin:/bin" ALLOW_CUSTOM_RESTORE=1
    FAKE_PSQL_STDIN="$stdin")
  printf 'RESTORE TEST\n' | "${nap[@]}" "$ROOT/scripts/restore-db.sh" "$tep" "$TEST_ENV" >"$out" 2>&1 || \
    fail "restore failed with the _he_thong companion"
  awk '/^CREATE TABLE public\.appointment/ { p = NR } /^COPY supabase_migrations/ { s = NR }
       /schema_migrations\) <> 2 / { d = NR } END { exit !(p && s > p && d > s) }' "$stdin" || \
    fail "restore did not load _he_thong after public, or does not check the ledger count"

  # Đích đã có sẵn schema → dừng trước khi nạp.
  if printf 'RESTORE TEST\n' | "${nap[@]}" FAKE_CO_SAN_HE_THONG=1 "$ROOT/scripts/restore-db.sh" "$tep" "$TEST_ENV" >"$out" 2>&1; then
    fail "restore accepted a target that already has a migration ledger"
  fi

  # Tệp kèm hỏng/mất mà manifest có nhắc → kiểm và nạp đều phải kêu.
  cp "$kem" "$TMP_ROOT/kem-tot"; printf 'RAC' >> "$kem"
  if "${kiem[@]}" >/dev/null 2>&1; then fail "verifier accepted a corrupted _he_thong companion"; fi
  rm -f "$kem"
  if "${kiem[@]}" >/dev/null 2>&1; then fail "verifier accepted a missing _he_thong companion"; fi
  if printf 'RESTORE TEST\n' | "${nap[@]}" "$ROOT/scripts/restore-db.sh" "$tep" "$TEST_ENV" >"$out" 2>&1; then
    fail "restore silently went on without the _he_thong companion"
  fi
  grep -q 'thiếu tệp sổ migration' "$out" || fail "restore did not say which companion is missing"
  printf 'RESTORE TEST\n' | "${nap[@]}" RESTORE_BO_QUA_HE_THONG=1 "$ROOT/scripts/restore-db.sh" "$tep" "$TEST_ENV" >"$out" 2>&1 || \
    fail "restore has no way forward when the companion is truly lost"
  grep -q 'KHÔNG CÓ SỔ MIGRATION' "$out" || fail "restore without the ledger did not warn"

  # Bản sao lưu CŨ (manifest không nhắc tới) vẫn kiểm được, nạp được, và có cảnh báo.
  grep -v '^he_thong_' "$tep.manifest" > "$TMP_ROOT/m-cu"; mv "$TMP_ROOT/m-cu" "$tep.manifest"
  "${kiem[@]}" >/dev/null 2>"$out" || fail "verifier rejected a pre-_he_thong backup"
  grep -q 'KHÔNG có sổ migration' "$out" || fail "verifier did not flag a pre-_he_thong backup"
  printf 'RESTORE TEST\n' | "${nap[@]}" "$ROOT/scripts/restore-db.sh" "$tep" "$TEST_ENV" >"$out" 2>&1 || \
    fail "restore rejected a pre-_he_thong backup"
  grep -q 'KHÔNG CÓ SỔ MIGRATION' "$out" || fail "restore of a pre-_he_thong backup did not warn"
  rm -rf "$dir"
}

test_uptime_kuma_setup_is_fail_closed() {
  local setup="$ROOT/scripts/setup-uptime-kuma.sh"
  [ -x "$setup" ] || fail "Uptime Kuma setup script is missing or not executable"
  grep -Fq 'http://api:8000/health/db' "$setup" || \
    fail "Uptime Kuma must monitor database readiness, not process liveness"
  grep -Fq 'KUMA_PASS:?set KUMA_PASS' "$setup" || \
    fail "Uptime Kuma setup must require an explicit admin password"
  if grep -Fq 'clinicai-kuma-2026' "$setup"; then
    fail "Uptime Kuma setup contains a default admin password"
  fi
  if grep -Fq '`docker cp`' "$setup"; then
    fail "Uptime Kuma setup executes backticks while rendering its heredoc"
  fi
}

test_compose_requires_explicit_runtime_env() {
  grep -Fq 'env_file: ["${CLINIC_ENV_FILE:?' "$ROOT/docker-compose.yml" || \
    fail "compose runtime env is not fail-closed"
  if grep -Fq 'env_file: [.env]' "$ROOT/docker-compose.yml"; then
    fail "compose still hardcodes the shared .env file"
  fi
}

test_deploy_is_pinned_and_serialized() {
  grep -Fq 'DEPLOY_EXPECTED_SHA' "$ROOT/scripts/deploy-backend.sh" || \
    fail "deploy script does not verify an expected commit"
  if grep -Eq 'cp +"?\$ENV_FILE"? +\.env|git pull --ff-only *\|\|' "$ROOT/scripts/deploy-backend.sh"; then
    fail "deploy script still copies shared env or swallows pull failure"
  fi
  # Ghim SHA chỉ có nghĩa khi KHÔNG còn đường nào kéo thêm commit giữa lúc soát
  # và lúc deploy (01/10: thiếu biến thì script tự `git pull` → prod lên bản chưa
  # soát). Bỏ qua dòng chú thích — chúng được phép kể lại chuyện đó.
  if grep -v '^[[:space:]]*#' "$ROOT/scripts/deploy-backend.sh" | grep -Eq 'git +(pull|fetch)'; then
    fail "deploy script can still pull/fetch new commits, which defeats SHA pinning"
  fi
  # Kiểm CÓ XẾP HÀNG hay không. Thứ nó bảo vệ là: hai lần deploy chạy chung một
  # máy Docker thì không được chồng lên nhau. Trước 01/10/2026 bài này dò nhóm
  # `concurrency` trong .github/workflows/cd.yml; CD tự động đã chết (runner VPS
  # cũ chết, GitHub Actions hỏng thanh toán), cd.yml đã gỡ, deploy làm tay trên
  # VPS — nên giờ khoá xếp hàng nằm ở chính deploy-backend.sh.
  grep -Fq 'CLINIC_DEPLOY_LOCK' "$ROOT/scripts/deploy-backend.sh" || \
    fail "deploy script has no shared deploy lock"
  grep -Eq 'if ! mkdir "\$LOCK_DIR"' "$ROOT/scripts/deploy-backend.sh" || \
    fail "deploy script does not refuse to run while another deploy holds the lock"

  grep -Fq './scripts/tests/test-infra-safety.sh' "$ROOT/.github/workflows/ci.yml" || \
    fail "CI does not execute the infrastructure safety smoke tests"

  # A restore drill that nobody is told to run decays into a file in scripts/.
  # It found that the backup could not be restored at all, so the runbook has to
  # keep telling people to run it.
  [ -x "$ROOT/scripts/restore-drill.sh" ] || fail "restore drill is missing or not executable"
  grep -Fq 'scripts/restore-drill.sh' "$ROOT/docs/VAN-HANH-MAY-CHU.md" || \
    fail "runbook does not tell anyone to run the restore drill"
  grep -Fq 'restore_order=auth-then-public' "$ROOT/scripts/backup-db.sh" || \
    fail "backup no longer records the restore order the drill depends on"
  for workflow in ci.yml; do
    grep -Fq 'contents: read' "$ROOT/.github/workflows/$workflow" || \
      fail "$workflow does not use least-privilege repository contents access"
  done
}

test_deploy_precreates_bind_dirs() {
  # Docker tự tạo thư mục ổ bind bằng quyền DAEMON — tức root — khi nó chưa tồn
  # tại. Container thì chạy bằng appuser (uid 1000). Đo trên bản thật 08/08:
  # `touch /var/lib/clinicai/media/x` → Permission denied. Backend không ghi
  # nổi một tấm ảnh siêu âm nào suốt từ ngày dựng, và hỏng im lặng vì chưa ai
  # upload. Deploy phải tạo trước, bằng chính người deploy.
  local deploy="$ROOT/scripts/deploy-backend.sh"
  grep -Fq 'mkdir -p "$d"' "$deploy" ||     fail "deploy does not pre-create the bind-mount directories"
  grep -Fq 'MEDIA_BIND' "$deploy" ||     fail "deploy does not resolve MEDIA_DIR before compose up"
  # Phải chạy TRƯỚC `up -d`, không thì Docker đã tạo bằng root mất rồi.
  local mkdir_line up_line
  mkdir_line=$(grep -n 'mkdir -p "$d"' "$deploy" | head -1 | cut -d: -f1)
  up_line=$(grep -n '"${COMPOSE\[@\]}" up -d' "$deploy" | head -1 | cut -d: -f1)
  [ -n "$mkdir_line" ] && [ -n "$up_line" ] && [ "$mkdir_line" -lt "$up_line" ] ||     fail "bind directories are created after compose up (too late — Docker already made them root-owned)"
}

test_deploy_rolls_back_when_initial_up_fails() {
  local deploy_repo="$TMP_ROOT/deploy-rollback-repo"
  local previous_repo="$TMP_ROOT/deploy-previous-release"
  local deploy_secrets="$TMP_ROOT/deploy-rollback-secrets"
  local deploy_tmp="$TMP_ROOT/deploy-rollback-tmp"
  local docker_log="$TMP_ROOT/deploy-docker.log"
  local deploy_output="$TMP_ROOT/deploy-rollback.out"
  local previous_env="$deploy_secrets/previous.env"
  local sha

  mkdir -p "$deploy_repo/scripts/lib" "$previous_repo" "$deploy_secrets" "$deploy_tmp"
  cp "$ROOT/scripts/deploy-backend.sh" "$deploy_repo/scripts/deploy-backend.sh"
  cp "$ROOT/scripts/lib/gio-kham.sh" "$ROOT/scripts/lib/prod-chan-de.sh" "$deploy_repo/scripts/lib/"
  chmod +x "$deploy_repo/scripts/deploy-backend.sh"
  printf '%s\n' 'services: {}' > "$deploy_repo/docker-compose.yml"
  printf '%s\n' 'services: {}' > "$previous_repo/docker-compose.yml"
  touch "$deploy_repo/.new-release-marker" "$previous_repo/.previous-release-marker"
  cat > "$deploy_secrets/.env.prod" <<'ENV'
APP_ENV=production
COMPOSE_PROJECT_NAME=clinicai_prod
IMAGE_TAG=prod
SITE_ADDRESS=:80
SUPABASE_URL=https://prod.example.test
SUPABASE_ANON_KEY=anon-test
SUPABASE_SERVICE_ROLE_KEY=svc-test
DATABASE_URL=postgresql://test:test@db.example.test:5432/test
BACKEND_API_KEY=be-test
COMPOSE_PROFILES=
ENV
  cp "$deploy_secrets/.env.prod" "$previous_env"
  printf 'source=%s\nenv=%s\n' "$previous_repo" "$previous_env" \
    > "$deploy_secrets/.active-state-prod"

  cat > "$FAKE_BIN/docker" <<'DOCKER'
#!/bin/bash
set -eu
printf '%s|%s\n' "$PWD" "$*" >> "${FAKE_DOCKER_LOG:?}"
if [ "${1:-}" = "image" ] && [ "${2:-}" = "inspect" ]; then
  case "$*" in
    *clinicai-api:prod*) echo "sha256:old-api" ;;
    *clinicai-dashboard:prod*) echo "sha256:old-dashboard" ;;
    *) exit 1 ;;
  esac
  exit 0
fi
if [ "${1:-}" = "tag" ]; then
  exit 0
fi
if [ "${1:-}" = "inspect" ]; then
  echo healthy
  exit 0
fi
for arg in "$@"; do
  if [ "$arg" = "ps" ]; then
    echo fake-container-id
    exit 0
  fi
  if [ "$arg" = "up" ]; then
    if [ -f "$PWD/.new-release-marker" ]; then
      exit 42
    fi
    if [ -f "$PWD/.previous-release-marker" ]; then
      exit "${FAKE_ROLLBACK_UP_FAIL:-0}"
    fi
  fi
done
exit 0
DOCKER
  chmod +x "$FAKE_BIN/docker"

  git -C "$deploy_repo" init -q
  git -C "$deploy_repo" add .new-release-marker docker-compose.yml scripts/deploy-backend.sh scripts/lib
  git -C "$deploy_repo" -c user.name=Test -c user.email=test@example.test commit -qm init
  sha="$(git -C "$deploy_repo" rev-parse HEAD)"

  if HOME="$TEST_HOME" TMPDIR="$deploy_tmp" PATH="$FAKE_BIN:/usr/bin:/bin" \
    CLINIC_PATH_PREFIX="$FAKE_BIN" CLINIC_ENV_DIR="$deploy_secrets" \
    CLINIC_DEPLOY_LOCK="$deploy_tmp/deploy.lock" DEPLOY_EXPECTED_SHA="$sha" \
    DEPLOY_SOURCE_REF=main FAKE_DOCKER_LOG="$docker_log" \
    "$deploy_repo/scripts/deploy-backend.sh" prod >"$deploy_output" 2>&1; then
    fail "deploy reported success after the new compose up failed"
  fi
  grep -q 'deploy-previous-release|.* up -d' "$docker_log" || \
    fail "deploy did not run compose up from the previous release"
  grep -q 'rollback health verified' "$deploy_output" || \
    fail "deploy did not health-check a successful rollback"
  grep -q 'tag sha256:old-api clinicai-api:prod' "$docker_log" || \
    fail "deploy did not restore the previous API image tag"
  grep -q 'tag sha256:old-dashboard clinicai-dashboard:prod' "$docker_log" || \
    fail "deploy did not restore the previous dashboard image tag"
  grep -Fxq "source=$previous_repo" "$deploy_secrets/.active-state-prod" || \
    fail "failed deployment replaced the previous active release state"

  : > "$docker_log"
  if HOME="$TEST_HOME" TMPDIR="$deploy_tmp" PATH="$FAKE_BIN:/usr/bin:/bin" \
    CLINIC_PATH_PREFIX="$FAKE_BIN" CLINIC_ENV_DIR="$deploy_secrets" \
    CLINIC_DEPLOY_LOCK="$deploy_tmp/deploy.lock" DEPLOY_EXPECTED_SHA="$sha" \
    DEPLOY_SOURCE_REF=main FAKE_DOCKER_LOG="$docker_log" \
    FAKE_ROLLBACK_UP_FAIL=43 \
    "$deploy_repo/scripts/deploy-backend.sh" prod >"$deploy_output" 2>&1; then
    fail "deploy reported success when both new and rollback compose up failed"
  fi
  grep -q 'deploy-previous-release|.* up -d' "$docker_log" || \
    fail "deploy did not attempt the rollback compose up"
  grep -q 'rollback compose up failed' "$deploy_output" || \
    fail "set -e cut off controlled handling of a failed rollback compose up"
}

test_deploy_exact_sha_smoke() {
  local deploy_repo="$TMP_ROOT/deploy-repo"
  local deploy_secrets="$TMP_ROOT/deploy-secrets"
  local deploy_tmp="$TMP_ROOT/deploy-tmp"
  mkdir -p "$deploy_repo/scripts/lib" "$deploy_secrets" "$deploy_tmp"
  cp "$ROOT/scripts/deploy-backend.sh" "$deploy_repo/scripts/deploy-backend.sh"
  cp "$ROOT/scripts/lib/gio-kham.sh" "$ROOT/scripts/lib/prod-chan-de.sh" "$deploy_repo/scripts/lib/"
  chmod +x "$deploy_repo/scripts/deploy-backend.sh"
  cat > "$deploy_secrets/.env.prod" <<'ENV'
APP_ENV=production
COMPOSE_PROJECT_NAME=clinicai_prod
IMAGE_TAG=prod
SITE_ADDRESS=:80
SUPABASE_URL=https://prod.example.test
SUPABASE_ANON_KEY=anon-test
SUPABASE_SERVICE_ROLE_KEY=svc-test
DATABASE_URL=postgresql://test:test@db.example.test:5432/test
BACKEND_API_KEY=be-test
ENV
  cat > "$FAKE_BIN/docker" <<'DOCKER'
#!/bin/bash
set -eu
if [ "${1:-}" = "image" ] && [ "${2:-}" = "inspect" ]; then
  exit 1
fi
if [ "${1:-}" = "inspect" ]; then
  echo healthy
  exit 0
fi
for arg in "$@"; do
  if [ "$arg" = "ps" ]; then
    echo fake-container-id
    exit 0
  fi
done
exit 0
DOCKER
  chmod +x "$FAKE_BIN/docker"

  # Repo giả mang ĐÚNG .gitignore của repo thật. Từ 16/09/2026 deploy ghi mốc
  # vào thư mục ops (mặc định ./.ops-status, bên trong repo). Trên VPS thư mục
  # ấy được .gitignore che nên cây vẫn sạch; thiếu tệp này thì lần deploy thứ
  # hai trong bài kiểm bị chặn ở "dirty worktree" trước khi tới phép kiểm ref.
  cp "$ROOT/.gitignore" "$deploy_repo/.gitignore"
  git -C "$deploy_repo" init -q
  git -C "$deploy_repo" add .gitignore scripts/deploy-backend.sh scripts/lib
  git -C "$deploy_repo" -c user.name=Test -c user.email=test@example.test commit -qm init
  local sha
  sha="$(git -C "$deploy_repo" rev-parse HEAD)"

  HOME="$TEST_HOME" TMPDIR="$deploy_tmp" PATH="$FAKE_BIN:/usr/bin:/bin" \
    CLINIC_PATH_PREFIX="$FAKE_BIN" CLINIC_ENV_DIR="$deploy_secrets" \
    CLINIC_DEPLOY_LOCK="$deploy_tmp/deploy.lock" DEPLOY_EXPECTED_SHA="$sha" \
    DEPLOY_SOURCE_REF=main "$deploy_repo/scripts/deploy-backend.sh" prod >/dev/null
  [ ! -e "$deploy_repo/.env" ] || fail "deploy copied secrets into a shared .env"
  [ -f "$deploy_secrets/.active-state-prod" ] || fail "deploy did not atomically record active release state"
  active_env="$(grep -E '^env=' "$deploy_secrets/.active-state-prod" | cut -d= -f2-)"
  [ -f "$active_env" ] || fail "active env revision does not exist"
  [ "$(file_mode "$active_env")" = "600" ] || \
    fail "active env revision is not mode 600"

  # Nguồn bản phát hành là bản CHỤP bất biến theo SHA, không phải chính checkout:
  # checkout trên VPS đổi SHA sau mỗi lần deploy, nên rollback ở lần sau sẽ chạy
  # compose của bản MỚI với ảnh của bản cũ.
  local active_src
  active_src="$(grep -E '^source=' "$deploy_secrets/.active-state-prod" | cut -d= -f2-)"
  [ "$active_src" = "$deploy_secrets/.release-source-prod/$sha" ] && [ -d "$active_src" ] || \
    fail "pinned deploy did not snapshot the release source (source=$active_src)"

  if HOME="$TEST_HOME" TMPDIR="$deploy_tmp" PATH="$FAKE_BIN:/usr/bin:/bin" \
    CLINIC_PATH_PREFIX="$FAKE_BIN" CLINIC_ENV_DIR="$deploy_secrets" \
    CLINIC_DEPLOY_LOCK="$deploy_tmp/deploy.lock" DEPLOY_EXPECTED_SHA=0000000000000000000000000000000000000000 \
    DEPLOY_SOURCE_REF=main "$deploy_repo/scripts/deploy-backend.sh" prod >/dev/null 2>&1; then
    fail "deploy accepted the wrong commit SHA"
  fi

  # prod KHÔNG có đường không-ghim. Khẳng định theo thông điệp (mọi cổng sau đó
  # cũng thoát khác 0, nên "thất bại" đơn thuần không chứng minh được gì).
  deploy_prod() {
    env HOME="$TEST_HOME" TMPDIR="$deploy_tmp" PATH="$FAKE_BIN:/usr/bin:/bin" \
      CLINIC_PATH_PREFIX="$FAKE_BIN" CLINIC_ENV_DIR="$deploy_secrets" \
      CLINIC_DEPLOY_LOCK="$deploy_tmp/deploy.lock" "$@" \
      "$deploy_repo/scripts/deploy-backend.sh" prod
  }
  local pin_out="$deploy_tmp/pin.log" pin_rc=0
  deploy_prod >"$pin_out" 2>&1 || pin_rc=$?
  [ "$pin_rc" = "2" ] || fail "prod without DEPLOY_EXPECTED_SHA exited $pin_rc, expected 2"
  grep -q 'phải ghim commit' "$pin_out" || \
    fail "prod without DEPLOY_EXPECTED_SHA was refused, but not because of the pin: $(cat "$pin_out")"
  deploy_prod DEPLOY_EXPECTED_SHA="${sha:0:12}" DEPLOY_SOURCE_REF=main >"$pin_out" 2>&1 && \
    fail "prod accepted an abbreviated SHA"
  grep -q '40 ký tự' "$pin_out" || \
    fail "abbreviated SHA was refused, but not because of its length: $(cat "$pin_out")"
  # Đã ghim SHA vẫn phải đứng đúng nhánh: SHA đúng trên nhánh lạ là bản chưa qua `main`.
  git -C "$deploy_repo" checkout -q -B nhanh-la
  deploy_prod DEPLOY_EXPECTED_SHA="$sha" >"$pin_out" 2>&1 && \
    fail "prod accepted a pinned SHA while on a non-main branch"
  grep -q "must deploy from" "$pin_out" || \
    fail "non-main branch was refused, but not because of the ref: $(cat "$pin_out")"
  git -C "$deploy_repo" checkout -q -B main
  deploy_prod DEPLOY_EXPECTED_SHA="$sha" >/dev/null 2>&1 || \
    fail "prod refused a pinned SHA on branch main (no DEPLOY_SOURCE_REF)"

  # ── GIỜ KHÁM: prod dừng TRƯỚC khi dựng gì (20/11: deploy 16:23 thứ 6 giữa ca,
  # vì tưởng script chặn). FAKE_DATE_UTC là giờ UTC: VN = UTC + 7.
  # Mã 3 + câu "GIỜ KHÁM", và chưa tới bước build.
  local gio_utc
  for gio_utc in "5 09" "1 09" "3 15" "6 00" "7 15" "5 16" "5 08" "5 23"; do
    pin_rc=0
    deploy_prod FAKE_DATE_UTC="$gio_utc" DEPLOY_EXPECTED_SHA="$sha" >"$pin_out" 2>&1 || pin_rc=$?
    case "$gio_utc" in
      # 23h thứ 6 VN (hết giờ), 15h thứ 6 VN (chưa mở), 6h thứ 7 VN (chưa mở) — deploy được
      "5 16"|"5 08"|"5 23")
        [ "$pin_rc" = "0" ] || fail "prod refused a deploy at UTC '$gio_utc' (outside clinic hours): $(cat "$pin_out")" ;;
      *)
        [ "$pin_rc" = "3" ] || fail "prod deploy at UTC '$gio_utc' (clinic hours) exited $pin_rc, expected 3: $(cat "$pin_out")"
        grep -q 'GIỜ KHÁM' "$pin_out" || fail "clinic-hours refusal did not say why: $(cat "$pin_out")"
        grep -q 'DEPLOY_KHAN_LY_DO=' "$pin_out" || fail "clinic-hours refusal did not say how to proceed in an emergency"
        if grep -q '\[3/6\] build' "$pin_out"; then fail "prod built images during clinic hours"; fi ;;
    esac
  done
  # Biến của staging KHÔNG mở được prod: prod đòi lý do viết ra.
  pin_rc=0
  deploy_prod FAKE_DATE_UTC="5 09" CHO_PHEP_GIO_KHAM=1 DEPLOY_EXPECTED_SHA="$sha" >"$pin_out" 2>&1 || pin_rc=$?
  [ "$pin_rc" = "3" ] || fail "CHO_PHEP_GIO_KHAM=1 opened a prod deploy during clinic hours (exit $pin_rc)"
  # Lý do quá ngắn ("x", "khan") không phải lý do.
  pin_rc=0
  deploy_prod FAKE_DATE_UTC="5 09" DEPLOY_KHAN_LY_DO="khan" DEPLOY_EXPECTED_SHA="$sha" >"$pin_out" 2>&1 || pin_rc=$?
  [ "$pin_rc" = "3" ] || fail "a too-short DEPLOY_KHAN_LY_DO opened a prod deploy during clinic hours (exit $pin_rc)"
  # Lối thoát khẩn: có lý do thì đi tiếp, in cảnh báo, và lý do nằm trong mốc
  # deploy (màn Ops "Nhật ký vận hành" đọc deploy-status.json / deploy-history.jsonl).
  deploy_prod FAKE_DATE_UTC="5 09" DEPLOY_KHAN_LY_DO='quầy thu lỗi 500 "khẩn"' \
    DEPLOY_EXPECTED_SHA="$sha" >"$pin_out" 2>&1 || \
    fail "prod refused an emergency deploy with a written reason: $(cat "$pin_out")"
  grep -q 'KHẨN' "$pin_out" || fail "emergency deploy during clinic hours printed no warning"
  local trang_thai="$deploy_repo/.ops-status/production/deploy-status.json"
  grep -q 'KHẨN giờ khám: quầy thu lỗi 500 khẩn' "$trang_thai" || \
    fail "emergency reason was not recorded in deploy-status.json: $(cat "$trang_thai")"
  python3 -c 'import json,sys; json.load(open(sys.argv[1]))' "$trang_thai" || \
    fail "deploy-status.json is not valid JSON after an emergency reason"
  tail -n 1 "$deploy_repo/.ops-status/production/deploy-history.jsonl" | grep -q 'KHẨN giờ khám' || \
    fail "emergency reason was not recorded in deploy-history.jsonl"
  # Lý do tiếng Việt DÀI: mốc bị cắt cho vừa trường subject (≤ 200 ký tự), và
  # phải cắt ở ranh giới chữ. LC_ALL=C giả máy Linux không có locale UTF-8, nơi
  # `cut -c` cắt theo BYTE — cắt đôi "ẩ" là tệp UTF-8 hỏng, màn Ops (đọc
  # read_text utf-8) mất cả mốc lẫn 20 dòng lịch sử. Ba độ lệch 0/1/2 byte để
  # chắc chắn có một lần mốc cắt rơi giữa một chữ 3 byte.
  local lech
  for lech in "" "a" "aa"; do
    deploy_prod LC_ALL=C FAKE_DATE_UTC="5 09" \
      DEPLOY_KHAN_LY_DO="${lech}$(printf 'ẩ%.0s' $(seq 1 100))" \
      DEPLOY_EXPECTED_SHA="$sha" >"$pin_out" 2>&1 || \
      fail "prod refused an emergency deploy with a long reason: $(cat "$pin_out")"
    python3 - "$trang_thai" "$deploy_repo/.ops-status/production/deploy-history.jsonl" <<'PY' || \
      fail "long emergency reason broke the deploy marks (lệch '${lech}')"
import json, sys
for p in sys.argv[1:]:
    raw = open(p, "rb").read().decode("utf-8")  # ném nếu byte hỏng
    rows = [json.loads(l) for l in raw.splitlines() if l.strip()] if p.endswith(".jsonl") else [json.loads(raw)]
    assert all(len(r["subject"]) <= 200 for r in rows), rows
assert json.loads(open(sys.argv[1], encoding="utf-8").read())["subject"].startswith("KHẨN giờ khám: ")
PY
  done

  # Trunk-based moved this check from an equality test on a branch name to a
  # pattern test on a ref, and a pattern is much easier to get subtly wrong.
  # Both directions matter: prod must not accept a staging tag, and staging must
  # not accept main. The second one is what stops "just deploy staging quickly"
  # from putting untagged trunk on the staging stack.
  local ref_output="$deploy_tmp/wrong-ref.log"
  cp "$deploy_secrets/.env.prod" "$deploy_secrets/.env.staging"

  # The assertion is on the message, not just on a non-zero exit. Every later
  # gate in this script also exits non-zero, so "it failed" would keep passing
  # even if the ref check were deleted outright.
  local pair
  for pair in "prod staging-2026-01-01" "staging main"; do
    set -- $pair
    if HOME="$TEST_HOME" TMPDIR="$deploy_tmp" PATH="$FAKE_BIN:/usr/bin:/bin" \
      CLINIC_PATH_PREFIX="$FAKE_BIN" CLINIC_ENV_DIR="$deploy_secrets" \
      CLINIC_DEPLOY_LOCK="$deploy_tmp/deploy.lock" DEPLOY_EXPECTED_SHA="$sha" \
      DEPLOY_SOURCE_REF="$2" \
      "$deploy_repo/scripts/deploy-backend.sh" "$1" >"$ref_output" 2>&1; then
      fail "$1 accepted ref $2"
    fi
    grep -q "must deploy from" "$ref_output" || \
      fail "$1 rejected ref $2, but not because of the ref: $(cat "$ref_output")"
  done

  rm -f "$deploy_secrets/.env.staging"

  # Profile `workers` (RabbitMQ) đã gỡ 24/11/2026: còn ai đặt nó thì deploy dừng.
  printf '%s\n' 'COMPOSE_PROFILES=workers' >> "$deploy_secrets/.env.prod"
  if HOME="$TEST_HOME" TMPDIR="$deploy_tmp" PATH="$FAKE_BIN:/usr/bin:/bin" \
    CLINIC_PATH_PREFIX="$FAKE_BIN" CLINIC_ENV_DIR="$deploy_secrets" \
    CLINIC_DEPLOY_LOCK="$deploy_tmp/deploy.lock" DEPLOY_EXPECTED_SHA="$sha" \
    DEPLOY_SOURCE_REF=main "$deploy_repo/scripts/deploy-backend.sh" prod >/dev/null 2>&1; then
    fail "deploy accepted the removed 'workers' profile"
  fi
}


test_compose_has_bounded_runtime_defaults() {
  # RabbitMQ gỡ 24/11/2026 — không được quay lại (outbox Postgres là đường duy nhất).
  # Đo khai báo service / biến, không đo chú thích (chú thích được kể lịch sử).
  if grep -Eq '^  rabbitmq:|^  worker:|RABBITMQ_' \
      "$ROOT/docker-compose.yml" "$ROOT/docker-compose.journald.yml" \
      "$ROOT/.env.example" "$ROOT/.env.prod.example" "$ROOT/.env.staging.example"; then
    fail "RabbitMQ config came back in compose or env templates"
  fi

  grep -Fq 'x-clinic-service-defaults:' "$ROOT/docker-compose.yml" || \
    fail "compose does not define shared security/logging defaults"
  [ "$(grep -Fc '<<: *clinic-service-defaults' "$ROOT/docker-compose.yml")" -ge 10 ] || \
    fail "not every compose service inherits the security/logging defaults"
  [ "$(grep -Ec '^    mem_limit:' "$ROOT/docker-compose.yml")" -ge 10 ] || \
    fail "not every compose service has a memory limit"
  [ "$(grep -Ec '^    pids_limit:' "$ROOT/docker-compose.yml")" -ge 10 ] || \
    fail "not every compose service has a PID limit"
}

# KHÔNG ĐÈ MẤT PROD (09/12/2026: 17:10 bản 32bdca72 đè b8b5dcd1 giữa giờ khám,
# mất mẫu đơn #706 + in A4 #707). Bản mới phải chứa bản đang chạy — đọc từ mốc
# deploy-status.json — chặn trước bước dựng; lối cố ý đè phải ghi lý do.
test_deploy_khong_de_mat_prod() {
  local repo="$TMP_ROOT/chan-de-repo" sec="$TMP_ROOT/chan-de-secrets" tmp="$TMP_ROOT/chan-de-tmp"
  local out="$TMP_ROOT/chan-de.out" status rc a b c
  mkdir -p "$repo/scripts/lib" "$sec" "$tmp"
  cp "$ROOT/scripts/deploy-backend.sh" "$repo/scripts/deploy-backend.sh"
  cp "$ROOT/scripts/lib/gio-kham.sh" "$ROOT/scripts/lib/prod-chan-de.sh" "$repo/scripts/lib/"
  cp "$ROOT/.gitignore" "$repo/.gitignore"
  chmod +x "$repo/scripts/deploy-backend.sh"
  printf '%s\n' APP_ENV=production COMPOSE_PROJECT_NAME=clinicai_prod IMAGE_TAG=prod SITE_ADDRESS=:80 \
    SUPABASE_URL=https://prod.example.test SUPABASE_ANON_KEY=a SUPABASE_SERVICE_ROLE_KEY=s \
    DATABASE_URL=postgresql://t:t@db.example.test:5432/t BACKEND_API_KEY=b > "$sec/.env.prod"
  cat > "$FAKE_BIN/docker" <<'DOCKER'
#!/bin/bash
if [ "${1:-}" = "image" ] && [ "${2:-}" = "inspect" ]; then exit 1; fi
if [ "${1:-}" = "inspect" ]; then echo healthy; exit 0; fi
for arg in "$@"; do [ "$arg" = "ps" ] && { echo fake-id; exit 0; }; done
exit 0
DOCKER
  chmod +x "$FAKE_BIN/docker"
  gitc() { git -C "$repo" -c user.name=T -c user.email=t@example.test "$@"; }
  gitc init -q -b main
  gitc add .gitignore scripts && gitc commit -qm "goc A"
  a="$(gitc rev-parse HEAD)"
  dp() {
    env HOME="$TEST_HOME" TMPDIR="$tmp" PATH="$FAKE_BIN:/usr/bin:/bin" CLINIC_PATH_PREFIX="$FAKE_BIN" \
      CLINIC_ENV_DIR="$sec" CLINIC_DEPLOY_LOCK="$tmp/lock" DEPLOY_SOURCE_REF=main \
      DEPLOY_EXPECTED_SHA="$(gitc rev-parse HEAD)" "$@" "$repo/scripts/deploy-backend.sh" prod >"$out" 2>&1
  }
  status="$repo/.ops-status/production/deploy-status.json"
  dang_chay() { sed -n 's/.*"sha": *"\([0-9a-f]*\)".*/\1/p' "$status"; }

  dp || fail "chan-de: lần deploy đầu (chưa có mốc) bị chặn: $(cat "$out")"
  [ "$(dang_chay)" = "$a" ] || fail "chan-de: mốc không ghi SHA A"
  echo b > "$repo/tinh-nang-b.txt" && gitc add tinh-nang-b.txt && gitc commit -qm "tinh nang B dang chay"
  b="$(gitc rev-parse HEAD)"
  dp || fail "chan-de: bản con của bản đang chạy bị chặn: $(cat "$out")"
  dp || fail "chan-de: deploy lại đúng bản đang chạy bị chặn: $(cat "$out")"

  # Bản C dựng từ A, KHÔNG chứa B — đúng hình 32bdca72 so với b8b5dcd1.
  gitc checkout -q -B main "$a" && gitc commit -q --allow-empty -m "nhanh cu C"
  c="$(gitc rev-parse HEAD)"
  rc=0; dp || rc=$?
  [ "$rc" = "4" ] || fail "chan-de: bản không chứa bản đang chạy thoát $rc, cần 4: $(cat "$out")"
  grep -q 'KHÔNG chứa' "$out" || fail "chan-de: chặn mà không nói vì sao: $(cat "$out")"
  grep -q 'tinh nang B dang chay' "$out" || fail "chan-de: không liệt kê commit sẽ mất"
  grep -q "git merge --no-ff $b" "$out" || fail "chan-de: không in lệnh gộp"
  if grep -q '\[2/6\]' "$out"; then fail "chan-de: đã sang bước 2 trước khi chặn"; fi
  [ "$(dang_chay)" = "$b" ] || fail "chan-de: mốc bị đổi dù đã chặn"
  rc=0; dp DEPLOY_CHO_DE_LY_DO="x" || rc=$?
  [ "$rc" = "4" ] || fail "chan-de: lý do quá ngắn vẫn cho đè (thoát $rc)"
  # Làm đúng lệnh gộp chốt in ra (C + merge B) → qua: đây là lối thoát thường gặp nhất.
  gitc merge -q --no-ff -m "gop C + B" "$b"
  dp || fail "chan-de: bản gộp theo lệnh in ra vẫn bị chặn: $(cat "$out")"
  # Bản chứa B dưới SHA KHÁC (cherry-pick, cùng nội dung) — không mất gì, cho qua.
  gitc checkout -q -B main "$c" && gitc cherry-pick "$b" >/dev/null
  dp || fail "chan-de: bản có B dạng cherry-pick bị chặn: $(cat "$out")"
  gitc checkout -q -B main "$c"
  rc=0; dp || rc=$?
  [ "$rc" = "4" ] || fail "chan-de: lùi về C (mất B) mà không chặn (thoát $rc)"
  dp DEPLOY_CHO_DE_LY_DO='lùi bản vì B lỗi "nặng"' || fail "chan-de: có lý do vẫn bị chặn: $(cat "$out")"
  [ "$(dang_chay)" = "$c" ] || fail "chan-de: đè có lý do nhưng mốc không đổi sang C"
  grep -q 'ĐÈ CÓ CHỦ Ý' "$status" || fail "chan-de: lý do đè không ghi vào mốc: $(cat "$status")"
  python3 -c 'import json,sys; json.load(open(sys.argv[1]))' "$status" || fail "chan-de: mốc hỏng JSON sau lý do đè"

  # `git cherry` lỗi → chặn (hàm chạy dưới `|| exit 4`, set -e tắt: rỗng ≠ "không mất gì").
  local git_gia="$tmp/git-gia"
  mkdir -p "$git_gia"
  printf '#!/bin/bash\n[ "$1" = cherry ] && exit 128\nexec /usr/bin/git "$@"\n' > "$git_gia/git"
  chmod +x "$git_gia/git"
  gitc checkout -q -B main "$a" && gitc commit -q --allow-empty -m "nhanh E"
  rc=0; dp PATH="$git_gia:$FAKE_BIN:/usr/bin:/bin" || rc=$?
  [ "$rc" = "4" ] && grep -q "git cherry' lỗi" "$out" || fail "chan-de: git cherry lỗi mà không chặn (thoát $rc): $(cat "$out")"

  # Mốc không đọc được / SHA đang chạy không có trong repo → chặn, không đoán;
  # có lý do viết ra thì đi tiếp.
  printf '{"sha": "hong"}\n' > "$status"
  rc=0; dp || rc=$?
  [ "$rc" = "4" ] && grep -q 'Không đọc được SHA' "$out" || fail "chan-de: mốc hỏng mà không chặn (thoát $rc)"
  printf '{"sha": "%s"}\n' "$(printf 'ab%.0s' $(seq 1 20))" > "$status"
  rc=0; dp || rc=$?
  [ "$rc" = "4" ] && grep -q 'KHÔNG có trong repo' "$out" || fail "chan-de: SHA lạ mà không chặn (thoát $rc)"
  dp DEPLOY_CHO_DE_LY_DO="dựng lại mốc deploy bị mất" || fail "chan-de: SHA lạ có lý do vẫn bị chặn: $(cat "$out")"
  printf '{"sha": "hong"}\n' > "$status"
  dp DEPLOY_CHO_DE_LY_DO="dựng lại mốc deploy bị hỏng" || fail "chan-de: mốc hỏng có lý do vẫn bị chặn: $(cat "$out")"
  # Không có mốc → cho qua nhưng NÓI ra.
  rm -f "$status"
  dp && grep -q 'chưa có mốc' "$out" || fail "chan-de: không có mốc mà không báo: $(cat "$out")"
}

test_compose_renders_every_profile_safely() {
  if ! command -v docker >/dev/null 2>&1 ||
     ! docker compose version >/dev/null 2>&1; then
    echo "SKIP: docker compose is unavailable; CI portability job must run this check"
    return
  fi

  CLINIC_ENV_FILE=.env.prod.example \
    docker compose --env-file "$ROOT/.env.prod.example" \
      -f "$ROOT/docker-compose.yml" -p clinicai_infra_test config --quiet

  CLINIC_ENV_FILE=.env.prod.example \
    docker compose --env-file "$ROOT/.env.prod.example" \
      -f "$ROOT/docker-compose.yml" -p clinicai_infra_test \
      --profile '*' config --format json |
    python3 -c '
import json
import sys

services = json.load(sys.stdin)["services"]
expected = {
    "api", "caddy", "cloudflared", "dashboard", "day-tep", "dozzle", "drive-xn",
    "media-quyen", "notification-relay", "pos-relay", "su-kien",
    "uptime-kuma",
}
assert set(services) == expected, set(services)
for name, service in services.items():
    assert service.get("mem_limit"), (name, "mem_limit")
    assert service.get("pids_limit"), (name, "pids_limit")
    assert service.get("security_opt") == ["no-new-privileges:true"], (
        name,
        "security_opt",
    )
    assert service.get("logging", {}).get("options") == {
        "max-file": "5",
        "max-size": "10m",
    }, (name, "logging")
'
}

test_repository_hygiene_and_test_doc_are_safe() {
  grep -Fqx '.headroom/' "$ROOT/.gitignore" || \
    fail "local Headroom agent memory is not ignored"
  grep -E 'Mật khẩu phòng khám.*secret manager' \
    "$ROOT/docs/legacy/Hướng dẫn test Dashboard.md" >/dev/null || \
    fail "dashboard test guide does not direct testers to the secret manager"
  if grep -E 'Mật khẩu phòng khám' "$ROOT/docs/legacy/Hướng dẫn test Dashboard.md" | \
      grep -vq 'secret manager'; then
    fail "dashboard test guide still embeds the clinic password"
  fi
}



# ── Chốt pre-commit: dữ liệu bệnh nhân và bí mật không được vào git ──────────
#
# BÀI NÀY PHẢI CHẠY TRONG CI. Một chốt an toàn không có bài kiểm chạy thật thì
# chỉ là một file bash người ta tin là đang chạy. Và nó phải thử ĐÚNG cái lối
# lọt đã tìm ra ngày 23/09/2026: stage bản bẩn rồi sửa sạch trên đĩa.

kho_thu() {
  # Một kho git thật, dùng một lần. `commit.gpgsign=false` và `user.*` đặt cứng
  # để bài kiểm không phụ thuộc cấu hình máy người chạy.
  local d="$1"
  mkdir -p "$d"
  git -C "$d" init -q
  git -C "$d" config user.email "test@dr4women.local"
  git -C "$d" config user.name "Test"
  git -C "$d" config commit.gpgsign false
  git -C "$d" config core.hooksPath "$ROOT/scripts/git-hooks"
  # Cần một commit gốc thì `git diff --cached` mới so được.
  : > "$d/.gitkeep"
  git -C "$d" add .gitkeep
  git -C "$d" commit -q -m "gốc"
}

# Trả 0 nếu hook CHẶN, 1 nếu hook cho qua.
hook_chan() {
  local d="$1"
  if git -C "$d" commit -q -m "thử" >/dev/null 2>&1; then
    return 1
  fi
  return 0
}

test_hook_chan_du_lieu_benh_nhan_va_bi_mat() {
  local d

  # (1) LỐI LỌT ĐÃ TÌM RA: stage bản bẩn, rồi sửa sạch trên ĐĨA mà không stage.
  #     Git commit bản ĐANG STAGE, nên hook phải soi bản ấy chứ không soi đĩa.
  d="$TMP_ROOT/hook1"; kho_thu "$d"
  printf "INSERT INTO public.patient (full_name) VALUES ('Nguyen A');\n" > "$d/x.sql"
  git -C "$d" add x.sql
  printf -- "-- đã dọn, không còn gì\n" > "$d/x.sql"   # đĩa sạch, KHÔNG stage
  hook_chan "$d" || fail "hook đọc file trên đĩa: bản staged có dữ liệu bệnh nhân vẫn lọt"

  # (2) Ngược lại: bản staged sạch thì không được chặn, dù đĩa đang bẩn.
  #     Một chốt kêu oan sẽ bị gõ --no-verify cho quen tay.
  d="$TMP_ROOT/hook2"; kho_thu "$d"
  printf -- "-- seed sạch\n" > "$d/x.sql"
  git -C "$d" add x.sql
  printf "INSERT INTO public.patient (full_name) VALUES ('Nguyen B');\n" > "$d/x.sql"
  hook_chan "$d" && fail "hook chặn oan: bản đang commit vốn sạch"

  # (3) Đổi tên KÈM thêm dữ liệu — trạng thái R, bản trước bỏ qua hoàn toàn.
  d="$TMP_ROOT/hook3"; kho_thu "$d"
  printf -- "-- vô hại\n" > "$d/cu.sql"
  git -C "$d" add cu.sql && git -C "$d" commit -q -m "thêm"
  git -C "$d" mv cu.sql moi.sql
  printf "INSERT INTO public.lab_result (test_code) VALUES ('X');\n" >> "$d/moi.sql"
  git -C "$d" add moi.sql
  hook_chan "$d" || fail "hook bỏ qua file đổi tên kèm thêm dữ liệu xét nghiệm"

  # (4) Seed danh mục vẫn phải qua: 21 migration trong kho có dạng này.
  d="$TMP_ROOT/hook4"; kho_thu "$d"
  printf "INSERT INTO public.node_definition (code) VALUES ('X');\n" > "$d/seed.sql"
  git -C "$d" add seed.sql
  hook_chan "$d" && fail "hook chặn oan seed danh mục"

  # (5) Bài kiểm lược đồ được phép tạo người giả — nếu không thì không chứng
  #     minh được RLS chặn ai.
  d="$TMP_ROOT/hook5b"; kho_thu "$d"
  mkdir -p "$d/supabase/tests"
  printf "INSERT INTO public.staff (full_name) VALUES ('RLS test A');\n" \
    > "$d/supabase/tests/rls.sql"
  git -C "$d" add supabase/tests/rls.sql
  hook_chan "$d" && fail "hook chặn oan bài kiểm lược đồ tạo người giả"

  # (6) …nhưng THẢ MỘT BẢN DUMP vào đó thì không lách được.
  d="$TMP_ROOT/hook5c"; kho_thu "$d"
  mkdir -p "$d/supabase/tests"
  printf -- "-- PostgreSQL database dump\nCOPY public.patient (id) FROM stdin;\n" \
    > "$d/supabase/tests/len-lut.sql"
  git -C "$d" add supabase/tests/len-lut.sql
  hook_chan "$d" || fail "giấu dump trong supabase/tests/ vẫn lọt"

  # (7) Bản dump thật vẫn phải chặn ở mọi loại file.
  d="$TMP_ROOT/hook7"; kho_thu "$d"
  printf -- "-- PostgreSQL database dump\nCOPY public.staff (id) FROM stdin;\n" > "$d/dump.sql"
  git -C "$d" add dump.sql
  hook_chan "$d" || fail "hook để lọt một bản dump database"
}

test_backup_rejects_failed_dump
test_backup_rejects_structurally_incomplete_dump
test_backup_creates_verified_archive
test_backup_don_theo_phut
test_backup_command_preflight_is_explicit
test_backup_rejects_small_archive_before_publish
test_backup_lock_rejects_a_concurrent_publisher
test_restore_is_atomic_and_explicit
test_backup_kem_so_migration_va_app_private
test_uptime_kuma_setup_is_fail_closed
test_backup_verifier_rejects_stale_and_small_artifacts
test_compose_requires_explicit_runtime_env
test_deploy_is_pinned_and_serialized
test_deploy_precreates_bind_dirs
test_deploy_rolls_back_when_initial_up_fails
test_deploy_exact_sha_smoke
test_deploy_khong_de_mat_prod
test_compose_has_bounded_runtime_defaults
test_compose_renders_every_profile_safely
test_repository_hygiene_and_test_doc_are_safe
# ĐỂ CUỐI CÙNG, CÓ CHỦ Ý: bài này cố ý làm hỏng một tệp media để thử người kiểm.
# Các bài khác lấy "tệp .sql.gz đầu tiên tìm thấy" trong cùng thư mục, nên một
# tệp hỏng còn sót lại là chúng kiểm nhầm bản sao lưu — và báo một lỗi nói về
# chuyện khác hẳn.
test_backup_kem_tep_chua_day_cfs
test_backup_includes_media_files
test_backup_bo_qua_media_tren_kho_ngoai_may
test_hook_chan_du_lieu_benh_nhan_va_bi_mat
echo "infra safety smoke tests: PASS"
