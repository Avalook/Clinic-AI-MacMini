#!/bin/bash
# Test chốt KHÔNG ĐÈ STAGING (scripts/lib/staging-chan-de.sh) trên một repo git tạm.
#
# Ba lần (02/10, 13/10, 08/12) một nhánh mới lên staging xoá mất tính năng đang
# thử ở đó, vì nhánh mới không chứa commit đang chạy. Chốt: ref mới phải chứa
# SHA ở dòng cuối nhật ký deploy staging, trừ khi STAGING_CHO_DE=1.
#
# Dựng: origin trần + một checkout "staging" đang đứng ở commit B (nhánh dang-chay).
#   main:        A
#   dang-chay:   A ─ B            ← staging đang chạy
#   khong-chua:  A ─ C            ← KHÔNG chứa B → phải chặn
#   co-chua:     A ─ B ─ D        ← chứa B → cho qua
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/clinicai-chan-de.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

fail() { echo "FAIL: $*" >&2; exit 1; }
g() { git -c user.name=t -c user.email=t@t -c init.defaultBranch=main -c commit.gpgsign=false "$@"; }

g init -q --bare "$TMP/origin.git"
g clone -q "$TMP/origin.git" "$TMP/lam" 2>/dev/null
cd "$TMP/lam"
echo a > f; g add f; g commit -qm A
g push -q origin HEAD:main
g checkout -qb dang-chay; echo b >> f; g commit -qam B; B="$(git rev-parse HEAD)"
g checkout -qb co-chua;   echo d >> f; g commit -qam D; D="$(git rev-parse HEAD)"
g checkout -q main
g checkout -qb khong-chua; echo c > g; g add g; g commit -qm C; C="$(git rev-parse HEAD)"
g push -q origin dang-chay co-chua khong-chua

g clone -q "$TMP/origin.git" "$TMP/staging" 2>/dev/null
cd "$TMP/staging"
g fetch -q origin dang-chay
g checkout -q --detach -f "$B"

NK="$TMP/state/clinicai-staging-deploy.log"
OUT="$TMP/out"

# chay NHAT_KY SHA_MOI REF — như deploy-staging.sh gọi; trả mã thoát của chốt.
chay() {
    ( cd "$TMP/staging"
      # shellcheck source=../lib/staging-chung.sh
      . "$ROOT/scripts/lib/staging-chung.sh"
      # shellcheck source=../lib/staging-chan-de.sh
      . "$ROOT/scripts/lib/staging-chan-de.sh"
      kiem_khong_de_staging "$@" ) >"$OUT" 2>&1
}
qua()  { chay "$@" || { cat "$OUT" >&2; fail "lẽ ra cho qua: $*"; }; }
chan() { if chay "$@"; then cat "$OUT" >&2; fail "lẽ ra phải CHẶN: $*"; fi; }
co()   { grep -Fq -- "$1" "$OUT" || { cat "$OUT" >&2; fail "thiếu chữ «$1» trong lời in ra"; }; }

# 1. Chưa có nhật ký (lần đầu) → cho qua.
qua "$NK" "$C" khong-chua
co "chưa có"

# Dòng nhật ký theo khuôn MỚI: ngày · nguồn · oneline · SHA đủ.
mkdir -p "$(dirname "$NK")"
printf '%s\t%s\t%s\t%s\n' "2026-12-08 13:45:00" "nhánh/tag dang-chay" "${B:0:8} B" "$B" > "$NK"

# 2. Ref mới KHÔNG chứa B → chặn, lời in đủ: nhánh, SHA, lúc nào, cách gộp, lối đè.
chan "$NK" "$C" khong-chua
co "dang-chay"; co "${B:0:8}"; co "2026-12-08 13:45:00"
co "git checkout -b gop-staging-"; co "$B"
co "git merge --no-ff origin/khong-chua"
co "STAGING_CHO_DE=1"

# 3. Ref mới chứa B → cho qua.
qua "$NK" "$D" co-chua
# 4. Deploy lại đúng bản đang chạy → cho qua.
qua "$NK" "$B" dang-chay

# 5. PR số → lời gộp dùng pull/<số>/head.
chan "$NK" "$C" 697
co "pull/697/head"

# 6. Đè có chủ ý → cho qua, in cảnh báo, GHI vào nhật ký (dòng '#').
STAGING_CHO_DE=1 qua "$NK" "$C" khong-chua
co "ĐÈ"
tail -1 "$NK" | grep -q "^#.*ĐÈ.*${B:0:8}.*${C:0:8}" || { cat "$NK" >&2; fail "đè mà không ghi nhật ký"; }

# 7. Dòng '#' cuối nhật ký không phải bản đang chạy — vẫn đọc dòng thật trước nó.
chan "$NK" "$C" khong-chua
co "${B:0:8}"

# 8. Khuôn CŨ (trước 08/12: chỉ có SHA ngắn đầu cột 3) vẫn đọc được.
printf '%s\t%s\t%s\n' "2026-12-07 10:00:00" "nhánh/tag dang-chay" "${B:0:8} B" > "$NK"
chan "$NK" "$C" khong-chua
co "${B:0:8}"
qua "$NK" "$D" co-chua

# 9. SHA trong nhật ký không có trong repo (cả origin) → không kiểm được → chặn.
printf '%s\t%s\t%s\t%s\n' "2026-12-08 09:00:00" "nhánh/tag mat" "deadbeef X" \
    "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef" > "$NK"
chan "$NK" "$D" co-chua
co "không kiểm được"
khong_lenh_gop() {
    if grep -Fq "git checkout -b" "$OUT"; then cat "$OUT" >&2; fail "in lệnh gộp khi không biết SHA"; fi
}
khong_lenh_gop

# 9b. Dòng nhật ký hỏng (thiếu cột SHA) → chặn, nói rõ dòng nào không đọc được.
printf '%s\t%s\n' "2026-12-08 09:00:00" "nhánh/tag hong" > "$NK"
chan "$NK" "$D" co-chua
co "không đọc được SHA"
khong_lenh_gop

# 10. deploy-staging.sh phải GỌI chốt trước khi checkout, và ghi SHA đủ vào nhật ký.
DS="$ROOT/scripts/deploy-staging.sh"
# Lệnh đứng đầu dòng (không phải comment, không phải `: kiem_…` hay `true || kiem_…`).
dong_goi="$(grep -nE '^[[:space:]]*kiem_khong_de_staging "\$NHAT_KY" "\$SHA" "\$REF"[[:space:]]*$' "$DS" | head -1 | cut -d: -f1 || true)"
dong_co="$(grep -n 'git checkout -q --detach -f "\$SHA"' "$DS" | head -1 | cut -d: -f1 || true)"
[ -n "$dong_goi" ] || fail "deploy-staging.sh không gọi kiem_khong_de_staging"
[ -n "$dong_co" ] || fail "deploy-staging.sh: không thấy dòng checkout"
[ "$dong_goi" -lt "$dong_co" ] || fail "chốt (dòng $dong_goi) phải chạy TRƯỚC checkout (dòng $dong_co)"
grep -Eq "printf '%s\\\\t%s\\\\t%s\\\\t%s\\\\n'.*\"\\\$SHA\" >> \"\\\$NHAT_KY\"" "$DS" || \
    fail "deploy-staging.sh phải ghi SHA đủ (cột 4) vào nhật ký"

echo "OK — chốt không đè staging: 11 ca"
