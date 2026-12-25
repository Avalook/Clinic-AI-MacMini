# shellcheck shell=bash
# DEPLOY KHÔNG GIÁN ĐOẠN — dùng bởi scripts/deploy-backend.sh khi DEPLOY_KIEU=xanh-lam.
# `source`, không chạy. Tài liệu: docs/DEPLOY-XANH-LAM.md.
#
# Deploy thường tạo lại api + dashboard tại chỗ: nhân viên thấy 502 khoảng một phút.
# Kiểu này:
#   1. dựng bản mới SONG SONG (api-moi, dashboard-moi), bản cũ vẫn phục vụ;
#   2. bản mới khoẻ → Caddy chuyển khách sang (reload, không ngắt ai);
#   3. theo dõi XL_NGAM_GIAY giây — hỏng hoặc Ctrl-C thì chuyển về bản cũ ngay;
#   4. thay bản chính + các worker bằng bản mới (khách đang ở bản tạm);
#   5. chuyển khách về bản chính, xoá bản tạm.
#
# ĐÍCH CỦA CADDY KHÔNG LƯU Ở ĐÂU: Caddyfile ghi `{$DASHBOARD_DICH:dashboard}`, lúc
# chuyển thì truyền biến cho đúng một lệnh `caddy reload`. Caddy khởi động lại vì bất
# cứ lý do gì là về `dashboard` — bản chính, lúc nào cũng là đích đúng khi yên.
#
# LUẬT: chưa CHẮC khách đã về bản chính thì KHÔNG xoá bản tạm. Lần deploy trước có thể
# dừng giữa chừng (mất SSH, máy khởi động lại) và để khách ở đó — nên cả kiểu thường
# cũng gọi `xl_don_lan_truoc` và `xl_ve_ban_chinh`.
#
# Dùng của deploy-backend.sh: COMPOSE, PROJECT, REPO, KIEU, PREVIOUS_RELEASE, OLD_API,
# OLD_DASH, TAG, env_value.

XL_SOCK="/run/caddy-admin.sock"
XL_RAM_MB="${XL_RAM_MB:-1536}"
XL_NGAM_GIAY="${XL_NGAM_GIAY:-60}"
XL_THAO_GIAY="${XL_THAO_GIAY:-30}"
XL_CHO_LAN="${XL_CHO_LAN:-60}"
XL_HUY=0

xl_loi() { echo "!! xanh-lam: $*" >&2; }

xl_caddy_cid() { "${COMPOSE[@]}" ps -q caddy 2>/dev/null | head -1; }

# Caddyfile của một cây mã nguồn (bản cũ: ảnh chụp bản đang chạy; bản mới: repo).
xl_caddyfile() {
  local ten
  ten="$(env_value CADDY_FILE)"
  ten="${ten:-./caddy/Caddyfile}"
  case "$ten" in /*) printf '%s\n' "$ten" ;; *) printf '%s\n' "$1/${ten#./}" ;; esac
}

# xl_chuyen <dashboard|dashboard-moi> <Caddyfile trên máy> — 0 khi Caddy ĐÃ đổi đích.
xl_chuyen() {
  local dich="$1" tep="$2" cid
  cid="$(xl_caddy_cid)"
  [ -n "$cid" ] || { xl_loi "không thấy container Caddy"; return 1; }
  # Đưa tệp vào bằng `docker cp`: Caddyfile gắn dạng MỘT FILE nên container còn thấy
  # inode cũ sau khi git thay tệp.
  docker cp "$tep" "$cid:/tmp/Caddyfile.xanh-lam" >/dev/null || return 1
  # Caddyfile không có chỗ đổi đích thì reload vẫn báo thành công mà không chuyển gì.
  docker exec -e "DASHBOARD_DICH=$dich" "$cid" \
    caddy adapt --config /tmp/Caddyfile.xanh-lam --adapter caddyfile 2>/dev/null \
    | grep -q "\"$dich:3000\"" || { xl_loi "Caddyfile không trỏ được sang $dich"; return 1; }
  docker exec -e "DASHBOARD_DICH=$dich" "$cid" \
    caddy reload --config /tmp/Caddyfile.xanh-lam --adapter caddyfile \
    --address "unix/$XL_SOCK" >/dev/null 2>&1 || { xl_loi "caddy reload sang $dich hỏng"; return 1; }
  echo "   khách đang được phục vụ bởi: $dich"
}

# xl_dua_ve <Caddyfile> — 0 khi CHẮC khách đang ở bản chính. Không reload được thì khởi
# động lại Caddy (đích mặc định là bản chính, ngắt ~10 giây), nhưng chỉ khi tệp nó SẮP
# nạp hợp lệ: khởi động lại đọc tệp trên máy, có thể đã khác tệp nó đang chạy.
xl_dua_ve() {
  local cid nguon _
  xl_chuyen dashboard "$1" && return 0
  cid="$(xl_caddy_cid)"
  [ -n "$cid" ] || return 1
  nguon="$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/etc/caddy/Caddyfile"}}{{.Source}}{{end}}{{end}}' "$cid")"
  if [ -z "$nguon" ] || ! docker cp "$nguon" "$cid:/tmp/Caddyfile.nap-lai" >/dev/null || \
     ! docker exec "$cid" caddy validate --config /tmp/Caddyfile.nap-lai --adapter caddyfile >/dev/null 2>&1; then
    xl_loi "Caddyfile trên máy không hợp lệ — KHÔNG khởi động lại Caddy"
    return 1
  fi
  echo "   khởi động lại Caddy để về bản chính (ngắt khoảng 10 giây)"
  docker restart "$cid" >/dev/null || { xl_loi "khởi động lại Caddy hỏng"; return 1; }
  for _ in $(seq 1 "$XL_CHO_LAN"); do
    xl_khoe caddy && return 0
    sleep 2
  done
  xl_loi "Caddy không khoẻ sau khi khởi động lại"
  return 1
}

# Tìm theo NHÃN: kiểu thường không nạp docker-compose.xanh-lam.yml nên compose không
# biết tới hai service này.
xl_cid_tam() {
  local s
  for s in dashboard-moi api-moi; do
    docker ps -aq --filter "label=com.docker.compose.project=$PROJECT" \
      --filter "label=com.docker.compose.service=$s"
  done
}

xl_xoa_ban_tam() {
  local c
  for c in $(xl_cid_tam); do
    docker stop "$c" >/dev/null 2>&1 || true
    docker rm -f "$c" >/dev/null 2>&1 || true
  done
}

# Gọi ở MỌI kiểu, trước khi dựng ảnh. Bản tạm còn sót nghĩa là khách CÓ THỂ đang ở đó.
# Kiểu thường không đưa về được thì vẫn đi tiếp, giữ bản tạm: chính lần deploy ấy sửa
# bản chính, và khách được đưa về sau khi nó khoẻ.
xl_don_lan_truoc() {
  [ -n "$(xl_cid_tam)" ] || return 0
  echo "==> [2b] còn bản tạm của lần deploy trước — đưa khách về bản chính rồi mới dọn"
  if xl_khoe api && xl_khoe dashboard && xl_dua_ve "$(xl_caddyfile "${PREVIOUS_RELEASE:-$REPO}")"; then
    sleep "$XL_THAO_GIAY"
    xl_xoa_ban_tam
    return 0
  fi
  xl_loi "chưa đưa được khách về bản chính — GIỮ bản tạm, nó có thể đang phục vụ khách"
  [ "$KIEU" = "thuong" ]
}

# Thẻ ảnh đã trỏ sang bản mới từ bước dựng ảnh. Bỏ bản mới thì trả thẻ về bản đang
# chạy, không thì lần `up` tình cờ sau đó dựng nhầm bản vừa bị loại.
xl_tra_the_anh() {
  [ -z "$OLD_API" ] || docker tag "$OLD_API" "clinicai-api:${TAG}"
  [ -z "$OLD_DASH" ] || docker tag "$OLD_DASH" "clinicai-dashboard:${TAG}"
}

xl_khoe() {
  local cid
  cid="$("${COMPOSE[@]}" --profile xanh-lam ps -q "$1" 2>/dev/null | head -1)"
  [ -n "$cid" ] && [ "$(docker inspect -f '{{.State.Health.Status}}' "$cid" 2>/dev/null)" = "healthy" ]
}

xl_doi_khoe() {
  local _
  for _ in $(seq 1 "$XL_CHO_LAN"); do
    xl_khoe "$1" && return 0
    [ "$XL_HUY" = "0" ] || return 1
    sleep 2
  done
  xl_loi "$1 không khoẻ sau $((XL_CHO_LAN * 2)) giây"
  return 1
}

xl_du_ram() {
  [ -r /proc/meminfo ] || { echo "   (không đọc được /proc/meminfo — bỏ qua kiểm RAM)"; return 0; }
  local con
  con="$(awk '/^MemAvailable:/{print int($2/1024)}' /proc/meminfo)"
  [ "${con:-0}" -ge "$XL_RAM_MB" ] || {
    xl_loi "RAM khả dụng ${con:-0}MB < ${XL_RAM_MB}MB — không đủ chỗ chạy hai bản cùng lúc"
    return 1
  }
  echo "   RAM khả dụng ${con}MB (cần ${XL_RAM_MB}MB)"
}

# Kiểm TRƯỚC KHI DỰNG ẢNH. Không đủ điều kiện thì DỪNG, không âm thầm lùi về kiểu
# có gián đoạn: người bấm tưởng khách không thấy gì.
xl_kiem_truoc() {
  local cid tep
  echo "==> [2b] xanh-lam: kiểm điều kiện chạy song song"
  cid="$(xl_caddy_cid)"
  if [ -z "$cid" ] || ! docker exec "$cid" test -S "$XL_SOCK"; then
    xl_loi "Caddy đang chạy chưa mở cổng đổi cấu hình ($XL_SOCK)"
    return 1
  fi
  if [ -z "$PREVIOUS_RELEASE" ] || [ -z "$OLD_API" ] || [ -z "$OLD_DASH" ]; then
    xl_loi "không có đủ bản đang chạy (mã nguồn + ảnh) để quay về"
    return 1
  fi
  tep="$(xl_caddyfile "$PREVIOUS_RELEASE")"
  if ! grep -q 'DASHBOARD_DICH' "$tep" 2>/dev/null; then
    xl_loi "bản prod đang chạy chưa hỗ trợ đổi đích"
    return 1
  fi
  xl_du_ram
}

# Mất SSH giữa chừng: dòng `echo` kế tiếp hỏng là `set -e` giết script lúc bản chính
# đang thay dở. Cho mọi dòng đi qua một tiến trình không chết theo màn hình.
xl_giu_dong_ra() {
  : > "$1"
  exec > >(
    trap '' HUP INT TERM PIPE
    while IFS= read -r dong; do
      printf '%s\n' "$dong" >> "$1"
      # Tiến trình con: bash giữ dòng ghi hỏng trong bộ đệm rồi đổ nhầm vào tệp trên.
      (printf '%s\n' "$dong") 2>/dev/null || true
    done
  ) 2>&1
}

# Gọi THẬT vào bản tạm, đúng đường khách đi. Trạng thái healthcheck của Docker không đủ:
# interval 15s × retries 5 nên bản đang "healthy" mà hỏng phải hơn 60 giây mới đổi màu —
# dài bằng cả cửa sổ theo dõi. xl_thu_ban_tam <giây chờ>; trả 1 kèm lý do trên stdout.
xl_thu_ban_tam() {
  local ra
  ra="$("${COMPOSE[@]}" --profile xanh-lam exec -T dashboard-moi curl -fsS -o /dev/null -m "$1" http://api-moi:8000/health/db 2>&1)" || {
    echo "giao diện mới không gọi được API mới — ${ra##*$'\n'}"; return 1; }
  ra="$("${COMPOSE[@]}" exec -T caddy wget -T "$1" -O /dev/null http://dashboard-moi:3000/login 2>&1)" || {
    echo "trang đăng nhập bản mới không mở được — ${ra##*$'\n'}"; return 1; }
}

# Bước 1–3. Trả 0: khách ĐANG ở bản tạm. Trả 1: bản chính cũ vẫn chạy; bản tạm đã dọn,
# trừ khi không chắc khách đã về (lúc ấy báo rõ và giữ nó).
xl_len_ban_tam() {
  local cu da_chuyen=0 hong="" het cid loi truot=0
  [ -z "$(xl_cid_tam)" ] || { xl_loi "còn bản tạm của lần trước — không đè lên"; return 1; }
  cu="$(xl_caddyfile "$PREVIOUS_RELEASE")"
  trap 'XL_HUY=1' INT TERM HUP
  echo "==> [4/6] xanh-lam: dựng bản mới song song (bản cũ vẫn phục vụ)"
  if ! xl_du_ram; then hong="thiếu RAM"
  elif ! "${COMPOSE[@]}" --profile xanh-lam up -d --no-deps api-moi || ! xl_doi_khoe api-moi; then hong="api-moi không lên"
  elif ! "${COMPOSE[@]}" --profile xanh-lam up -d --no-deps dashboard-moi || ! xl_doi_khoe dashboard-moi; then hong="dashboard-moi không lên"
  elif ! loi="$(xl_thu_ban_tam 10)"; then hong="$loi"
  elif [ "$XL_HUY" != "0" ]; then hong="người bấm dừng"
  elif ! xl_chuyen dashboard-moi "$cu"; then
    # reload hỏng có thể xảy ra SAU khi Caddy đã nhận cấu hình — cứ kéo về cho chắc.
    da_chuyen=1; hong="không chuyển được khách"
  else
    da_chuyen=1
    echo "==> [4a] xanh-lam: theo dõi ${XL_NGAM_GIAY}s — Ctrl-C để quay về bản cũ ngay"
    het=$(( $(date +%s) + XL_NGAM_GIAY ))
    cid="$(xl_caddy_cid)"
    # Trượt một lần có thể chỉ là chậm nhất thời: hai lần liền mới bỏ, và không hết giờ
    # khi lần cuối còn đang trượt.
    while [ "$(date +%s)" -lt "$het" ] || [ "$truot" -gt 0 ]; do
      if [ "$XL_HUY" != "0" ]; then hong="người bấm dừng"; break; fi
      if ! xl_khoe api-moi || ! xl_khoe dashboard-moi; then hong="bản mới hết khoẻ khi có khách"; break; fi
      if loi="$(xl_thu_ban_tam 5)"; then truot=0; else truot=$((truot + 1)); echo "   trượt lần $truot: $loi"; fi
      if [ "$truot" -ge 2 ]; then hong="khi đang có khách, $loi"; break; fi
      sleep 5 || true
    done
    # Đếm để người bấm nhìn, không tự quyết: 5xx có thể từ trước, từ đối tác ngoài.
    echo "   lỗi 5xx Caddy trả trong lúc theo dõi: $(docker logs --since "${XL_NGAM_GIAY}s" "$cid" 2>/dev/null | grep -cE '"status":5[0-9][0-9]' || true)"
  fi
  # Từ đây không nghe Ctrl-C nữa. Đi tiếp: bản chính bắt đầu bị thay. Quay về: bấm lần
  # hai sẽ cắt ngang lúc chờ người đang lưu dở.
  trap '' INT TERM HUP
  [ -n "$hong" ] || [ "$XL_HUY" = "0" ] || hong="người bấm dừng"
  if [ -z "$hong" ]; then
    # `docker compose` tự nghe Ctrl-C dù script đã chặn: bấm lúc này là huỷ bước thay.
    echo "   bản mới ổn — bắt đầu thay bản chính. ĐỪNG bấm Ctrl-C nữa."
    return 0
  fi
  xl_loi "BỎ BẢN MỚI: $hong"
  xl_tra_the_anh
  if [ "$da_chuyen" = "1" ]; then
    if ! xl_dua_ve "$cu"; then
      xl_loi "KHÔNG CHẮC khách đã về bản chính — GIỮ bản tạm (dashboard-moi), đừng xoá. Kiểm Caddy ngay."
      return 1
    fi
    # Request đang dở ở bản tạm phải chạy nốt rồi mới xoá nó (thử thật 25/12: xoá ngay
    # là 502 cho đúng những người vừa bấm lưu).
    sleep "$XL_THAO_GIAY"
  fi
  xl_xoa_ban_tam
  echo "   bản cũ vẫn đang phục vụ, không bị đụng tới." >&2
  return 1
}

# Bước 5: khách về bản chính, chờ việc đang dở ở bản tạm xong rồi xoá. Bản chính phải
# KHOẺ trước khi gọi. Không chuyển được thì GIỮ bản tạm — nó đang phục vụ khách.
xl_ve_ban_chinh() {
  xl_dua_ve "$(xl_caddyfile "$1")" || {
    xl_loi "khách VẪN Ở BẢN TẠM (dashboard-moi). Giữ nguyên nó; sửa rồi deploy lại."
    return 1
  }
  sleep "$XL_THAO_GIAY"
  xl_xoa_ban_tam
}

# Service được dựng lại khi lùi bản: bỏ Caddy và công cụ theo dõi. Dựng lại Caddy từ
# ảnh chụp bản cũ là đổi đường gắn tệp → container bị tạo lại → khách bị ngắt.
xl_service_lui() {
  "${COMPOSE[@]}" config --services | grep -vxE 'caddy|uptime-kuma|dozzle|cloudflared|api-moi|dashboard-moi'
}

# Lùi bản khi khách đang ở bản tạm. Caddy chỉ bị đụng khi CHÍNH NÓ hỏng (Caddyfile hay
# compose mới làm nó không lên) — lúc ấy khách đã đứt, phải dựng lại từ bản cũ.
xl_up_lui() {
  # shellcheck disable=SC2046
  "${COMPOSE[@]}" up -d --no-deps $(xl_service_lui) || return 1
  xl_khoe caddy || "${COMPOSE[@]}" up -d --no-deps --force-recreate caddy
}
