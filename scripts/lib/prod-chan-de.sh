#!/bin/bash
# CHỐT "KHÔNG ĐÈ MẤT PROD" — dùng bởi scripts/deploy-backend.sh prod.
#
# CHUYỆN ĐÃ XẢY RA (09/12/2026, giữa giờ khám): ba phiên AI soạn lệnh deploy prod
# song song, mỗi phiên từ nhánh mình nhớ. 16:38 bản d3c0c3aa đè 445d58ca (mất mẫu
# đơn thuốc #706); 17:10 bản 32bdca72 đè b8b5dcd1 (mất lại #706 và in đơn A4 #707).
# Script hồi đó chỉ kiểm "checkout đúng SHA đã ghim" — SHA đúng nhưng là bản THIẾU
# thì vẫn qua.
#
# Luật: bản mới phải CHỨA bản đang chạy (bản đang chạy là tổ tiên của bản mới).
# Bản đang chạy đọc từ mốc deploy-status.json mà chính deploy-backend.sh ghi ở
# lần thành công trước — không đọc từ trí nhớ hay tên nhánh.
#
# Cố ý lùi bản / bỏ một tính năng: DEPLOY_CHO_DE_LY_DO="<lý do, ≥ 10 ký tự>" —
# đi tiếp, in cảnh báo, ghi lý do vào mốc deploy (màn Ops). Giống DEPLOY_KHAN_LY_DO:
# bỏ bản đang chạy ở prod phải viết ra vì sao.
#
# Hàm: chan_de_prod <tệp deploy-status.json> <SHA mới>
#   0 — đi tiếp; đặt CHAN_DE_GHI (chuỗi ghi vào mốc, rỗng nếu không đè)
#   1 — DỪNG, chưa làm gì (in lý do + lệnh gộp ra stderr)

# Ký tự an toàn cho JSON của mốc deploy: bỏ nháy kép, gạch chéo, ký tự điều khiển.
_chan_de_lam_sach() {
  printf '%s' "$1" | tr '\r\n\t' '   ' | tr -d '"\\[:cntrl:]' | sed 's/^ *//; s/ *$//'
}

# Cho đè có chủ ý? Có lý do đủ dài thì in cảnh báo, đặt CHAN_DE_GHI, trả 0.
_chan_de_cho_de() {
  local ly_do
  ly_do="$(_chan_de_lam_sach "${DEPLOY_CHO_DE_LY_DO:-}")"
  if [ "${#ly_do}" -lt 10 ]; then
    return 1
  fi
  echo "!! ĐÈ CÓ CHỦ Ý bản prod đang chạy ($1). Lý do: ${ly_do}" >&2
  CHAN_DE_GHI="ĐÈ CÓ CHỦ Ý ${1:0:8}: ${ly_do} | "
  return 0
}

chan_de_prod() {
  local tep="$1" moi="$2" dang_chay
  CHAN_DE_GHI=""

  # Chưa từng deploy thành công bằng script này: không có gì để mất.
  # Nói ra, để mốc bị xoá / OPS_STATUS_DIR đổi chỗ không tắt chốt trong im lặng.
  if [ ! -f "$tep" ]; then
    echo "==> chưa có mốc $tep — không kiểm được bản đang chạy, đi tiếp" >&2
    return 0
  fi

  dang_chay="$(sed -n 's/.*"sha": *"\([0-9a-f]\{40\}\)".*/\1/p' "$tep" | head -1)"
  if [ -z "$dang_chay" ]; then
    echo "!! Không đọc được SHA đang chạy từ $tep — không biết bản mới có đè mất gì không." >&2
    _chan_de_cho_de "không rõ" && return 0
    echo "!! DỪNG: chưa làm gì. Kiểm tệp trên, hoặc cố ý đè: thêm DEPLOY_CHO_DE_LY_DO=\"<lý do>\" đầu lệnh." >&2
    return 1
  fi

  # Deploy lại đúng bản đang chạy (vd. đổi .env) — không đè gì.
  if [ "$dang_chay" = "$moi" ]; then
    return 0
  fi

  if ! git cat-file -e "${dang_chay}^{commit}" 2>/dev/null; then
    echo "!! Prod đang chạy $dang_chay nhưng commit đó KHÔNG có trong repo này — không kiểm được." >&2
    _chan_de_cho_de "$dang_chay" && return 0
    echo "!! DỪNG: chưa làm gì. Chạy 'git fetch origin' rồi thử lại." >&2
    return 1
  fi

  if git merge-base --is-ancestor "$dang_chay" "$moi"; then
    return 0
  fi

  # Không là tổ tiên nhưng mọi commit của bản đang chạy đã có trong bản mới dưới
  # SHA khác (cherry-pick/rebase, cùng nội dung — `git cherry` đánh dấu "-"):
  # không mất gì. 09/12 bản cứu b8b5dcd1 chứa d3c0c3aa theo đúng cách này.
  # Hàm được gọi dạng `chan_de_prod … || exit 4` nên `set -e` tắt bên trong: lỗi
  # của `git cherry` phải bắt tay, không thì kết quả rỗng = "không mất gì" (mở cửa).
  local cherry con_thieu
  if ! cherry="$(git cherry "$moi" "$dang_chay")"; then
    echo "!! 'git cherry' lỗi — không kiểm được bản mới có đè mất gì của ${dang_chay:0:8}." >&2
    _chan_de_cho_de "$dang_chay" && return 0
    echo "!! DỪNG: chưa làm gì." >&2
    return 1
  fi
  con_thieu="$(printf '%s\n' "$cherry" | sed -n 's/^+ //p')"
  if [ -z "$con_thieu" ]; then
    echo "==> bản mới chứa mọi thay đổi của bản đang chạy ${dang_chay:0:8} (dưới SHA khác) — đi tiếp" >&2
    return 0
  fi

  echo "!! Prod đang chạy $dang_chay." >&2
  echo "!! Bản mới $moi KHÔNG chứa bản đó → lên là MẤT các commit sau trên prod:" >&2
  printf '%s\n' "$con_thieu" | head -15 | while read -r c; do
    echo "!!     $(git log -1 --format='%h %s' "$c")"
  done >&2
  _chan_de_cho_de "$dang_chay" && return 0
  echo "!! Gộp trên máy dev (bản mới + bản đang chạy), đẩy lên, rồi deploy SHA của bản gộp:" >&2
  echo "!!     git fetch origin" >&2
  echo "!!     git checkout -b gop-prod-$(date '+%m%d-%H%M') $moi" >&2
  echo "!!     git merge --no-ff $dang_chay" >&2
  echo "!! Cố ý lùi bản / bỏ tính năng: thêm DEPLOY_CHO_DE_LY_DO=\"<lý do>\" đầu lệnh (ghi vào mốc deploy)." >&2
  echo "!! DỪNG: bản mới không chứa bản prod đang chạy — chưa làm gì." >&2
  return 1
}
