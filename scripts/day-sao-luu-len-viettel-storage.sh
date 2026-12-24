#!/usr/bin/env bash
# Đẩy bản sao lưu mới nhất lên Viettel Cloud File Storage — bản sao NGOÀI MÁY.
#
#   ./scripts/day-sao-luu-len-viettel-storage.sh
#
# KHÁC GÌ `day-sao-luu-len-viettel.sh`. File kia đẩy vào *database* Viettel
# (DBaaS) dưới dạng dòng `bytea`, và đường tới đó KHÔNG mã hoá được — máy chủ
# của họ từ chối SSL (`server does not support SSL`), nên dump có tên và hồ sơ
# bệnh nhân sẽ đi trần qua Internet. File này đẩy lên *ổ đĩa mạng* (vCFS), mount
# bằng SMB 3.1.1 có `seal` — mã hoá thật. Cùng một nhà cung cấp, hai đường rất
# khác nhau về an toàn; đây là đường nên dùng.
#
# CÁI BẪY LỚN NHẤT CỦA MỌI SCRIPT KIỂU NÀY, và vì sao có bước kiểm ở dưới:
# `/mnt/viettel-cfs` khi KHÔNG mount vẫn là một thư mục bình thường trên chính
# ổ đĩa của VPS. Mạng rớt, mount tuột — `cp` vẫn chạy ngon, script vẫn báo
# "đã đẩy", dung lượng vẫn tăng. Và bản sao "ngoài máy" ấy nằm đúng trên cái ổ
# nó đang bảo vệ. Hỏng kiểu đó không có triệu chứng nào cho tới ngày ổ chết.
# Nên: `mountpoint -q` là câu hỏi đầu tiên, và không có nó thì DỪNG.

set -euo pipefail
umask 077

DICH="${VIETTEL_CFS_DIR:-/mnt/viettel-cfs}/db-backups"
BACKUP_DIR="${CLINIC_BACKUP_DIR:-$HOME/backups/clinicai}"
GIU_LAI="${VIETTEL_CFS_GIU_LAI:-30}"          # số ĐÊM giữ lại (bản 02:xx)
GIU_15P_NGAY="${VIETTEL_CFS_GIU_15P_NGAY:-2}" # bản 15 phút chỉ giữ chừng này ngày

ts() { date "+%Y-%m-%d %H:%M:%S"; }
noi() { printf '[%s] %s\n' "$(ts)" "$*"; }
hong() { printf '[%s] LỖI: %s\n' "$(ts)" "$*" >&2; exit 1; }

# ── 1 · Ổ có THẬT SỰ được mount không ──────────────────────────────────────
mountpoint -q "${VIETTEL_CFS_DIR:-/mnt/viettel-cfs}" \
    || hong "${VIETTEL_CFS_DIR:-/mnt/viettel-cfs} KHÔNG được mount. Ghi vào đó lúc này là
       ghi lên chính ổ đĩa VPS — một bản sao 'ngoài máy' vô dụng. Sửa:
       sudo mount ${VIETTEL_CFS_DIR:-/mnt/viettel-cfs}   (xem /etc/fstab)"

# Mount đúng chỗ nhưng có mã hoá không? `seal` rơi mất là dữ liệu bệnh nhân đi
# trần mà mọi thứ khác trông vẫn bình thường.
findmnt -no OPTIONS "${VIETTEL_CFS_DIR:-/mnt/viettel-cfs}" | tr ',' '\n' | grep -qx seal \
    || hong "ổ đang mount KHÔNG có 'seal' — đường truyền không mã hoá. Mount lại theo /etc/fstab."

mkdir -p "$DICH"

# ── 2 · Tìm cặp mới nhất ───────────────────────────────────────────────────
# Hàm chung loại MỌI tệp đi kèm (_auth, _lich_su_notion) — chỉ loại _auth thì
# "mới nhất" ra tệp notion và bước dưới dừng vì thiếu auth (21/10/2026).
. "$(dirname "$0")/lib/chon-ban-sao.sh"
MOI_NHAT=$(chon_ban_chinh_moi_nhat "$BACKUP_DIR" "")
[ -n "$MOI_NHAT" ] || hong "không thấy bản sao lưu nào trong $BACKUP_DIR"

AUTH="${MOI_NHAT%.sql.gz}_auth.sql.gz"
# CẢ HAI HOẶC KHÔNG CẢ HAI. `staff.auth_user_id` có khoá ngoại tới `auth.users`;
# cất mỗi phần public là cất một bản không khôi phục nổi.
[ -f "$AUTH" ] || hong "thiếu tệp auth đi kèm: $(basename "$AUTH")"

bam() {
    if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}'
    else shasum -a 256 "$1" | awk '{print $1}'; fi
}

# ── 3 · Đẩy, rồi ĐỌC LẠI ĐỂ ĐỐI CHIẾU ──────────────────────────────────────
day_len() {
    local tep="$1" ten sha sha_ben_kia dich_tep
    ten=$(basename "$tep")
    dich_tep="$DICH/$ten"
    sha=$(bam "$tep")

    if [ -f "$dich_tep" ]; then
        if [ "$(bam "$dich_tep")" = "$sha" ]; then
            noi "  bỏ qua $ten (đã có, mã băm khớp)"
            return 0
        fi
        hong "  $ten đã có trên Viettel nhưng mã băm KHÁC — dừng, không ghi đè."
    fi

    # Ghi ra tên tạm rồi đổi tên: đứt mạng giữa chừng sẽ để lại `.dang-ghi`
    # thay vì một tệp cụt mang đúng tên thật — thứ mà lần khôi phục sau sẽ tin.
    cp "$tep" "${dich_tep}.dang-ghi" || hong "  ghi $ten thất bại"
    sync
    mv "${dich_tep}.dang-ghi" "$dich_tep"

    # ĐỌC LẠI. "Đã đẩy" mà không kiểm chỉ có nghĩa là lệnh không báo lỗi —
    # chưa phải là byte bên kia giống byte bên này.
    sha_ben_kia=$(bam "$dich_tep")
    [ "$sha_ben_kia" = "$sha" ] \
        || hong "  $ten: mã băm bên Viettel KHÁC bên này — dữ liệu hỏng trên đường."
    noi "  đã đẩy $ten ($(wc -c < "$tep" | tr -d ' ') byte, mã băm khớp)"
}

noi "Đẩy lên $DICH"
# Sổ migration + app_private. Thiếu thì vẫn đẩy phần còn lại, nhưng phải nói ra.
# Đẩy TRƯỚC bản chính: script nào chọn "tệp mới nhất theo giờ" trên kho này mà
# chưa biết tên _he_thong thì vẫn chọn đúng bản chính. Chạy trong vỏ con vì
# `day_len` hỏng là `exit`: tệp phụ kẹt không được giữ bản chính lại trên máy.
HE_THONG="${MOI_NHAT%.sql.gz}_he_thong.sql.gz"
if [ -f "$HE_THONG" ]; then
    ( day_len "$HE_THONG" ) || noi "  CẢNH BÁO: không đẩy được $(basename "$HE_THONG") — vẫn đẩy bản chính."
else noi "  CẢNH BÁO: THIẾU $(basename "$HE_THONG") — bản này nạp lại sẽ không có sổ migration và app_private."; fi

day_len "$MOI_NHAT"
day_len "$AUTH"

MANIFEST="${MOI_NHAT}.manifest"
[ -f "$MANIFEST" ] && day_len "$MANIFEST"

# Ảnh/video siêu âm nếu có. Ổ này 1 TB nên không cần trần 512MB như đường DBaaS.
MEDIA="${MOI_NHAT%.sql.gz}_media.tar.gz"
[ -f "$MEDIA" ] && day_len "$MEDIA" || noi "  (không có tệp media đi kèm)"

# Tệp kết quả CHƯA ĐẨY sang CFS (bản duy nhất đang nằm trên ổ VPS, 01/10/2026).
TEP_CHUA_DAY="${MOI_NHAT%.sql.gz}_tep-chua-day.tar"
[ -f "$TEP_CHUA_DAY" ] && day_len "$TEP_CHUA_DAY" || noi "  (không có tệp chờ đẩy CFS)"

# ── 4 · Dọn bản cũ, theo NGÀY GHI TRONG TÊN TỆP ────────────────────────────
# Bản đêm (02:xx, timer clinicai-backup) và bản 15 phút (7h–22h, timer
# clinicai-backup-15p) đổ chung thư mục này. Trước 03/11/2026 cả hai cùng giữ 30
# đêm → 5.343 tệp, 86 GB (≈60 bản 15 phút mỗi ngày, bản nào cũng to dần theo
# DB). Bản 15 phút chỉ để lùi trong ngày; lùi xa hơn thì bản đêm đủ.
# Đọc ngày giờ trong TÊN (…_YYYYMMDD_HHMMSS…), không theo mtime: chép lại kho
# thì mtime đổi, tên thì không. Mọi tệp đi kèm (_auth, .manifest, _media…) mang
# cùng dấu thời gian nên bị dọn cùng bản chính.
HAN_DEM=$(date -d "-${GIU_LAI} days" +%Y%m%d)
HAN_15P=$(date -d "-${GIU_15P_NGAY} days" +%Y%m%d)
SO_XOA=0
for f in "$DICH"/clinicai_*; do
    [ -f "$f" ] || continue
    [[ "$(basename "$f")" =~ _([0-9]{8})_([0-9]{2})[0-9]{4} ]] || continue
    ngay=${BASH_REMATCH[1]}; gio=${BASH_REMATCH[2]}
    if [ "$gio" = 02 ]; then han=$HAN_DEM; else han=$HAN_15P; fi
    if [[ "$ngay" < "$han" ]]; then rm -f "$f"; SO_XOA=$((SO_XOA + 1)); fi
done
noi "Đã dọn $SO_XOA tệp cũ (bản đêm giữ $GIU_LAI đêm, bản 15 phút giữ $GIU_15P_NGAY ngày)."

# ── 5 · Báo cáo ────────────────────────────────────────────────────────────
# Cộng cỡ từ một lần liệt kê — `du` trên ổ mạng (SMB) với nghìn tệp từng chạy
# quá 2 phút, mà script này chạy mỗi 15 phút.
SO_TEP=$(find "$DICH" -maxdepth 1 -type f | wc -l | tr -d ' ')
DUNG_LUONG=$(find "$DICH" -maxdepth 1 -type f -printf '%s\n' \
    | awk '{s+=$1} END {printf "%.1fG", s/1e9}')
CON_TRONG=$(df -h "$DICH" | tail -1 | awk '{print $4}')
noi "Trên Viettel Storage: $SO_TEP tệp, $DUNG_LUONG đã dùng, $CON_TRONG còn trống."

cat <<HD

Khôi phục từ bản trên Viettel Storage:
  cp /mnt/viettel-cfs/db-backups/<ten>.sql.gz ~/
  # rồi chạy scripts/restore-db.sh như với một bản sao lưu cục bộ.
HD
