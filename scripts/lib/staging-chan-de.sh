# shellcheck shell=bash
# CHỐT KHÔNG ĐÈ STAGING — `source` sau lib/staging-chung.sh (cần canh/dung/xong).
#
# Staging chỉ chạy MỘT nhánh. Ba lần (02/10, 13/10, 08/12) một nhánh mới lên
# staging đã xoá mất tính năng đang thử ở đó, vì nhánh mới không chứa commit
# đang chạy (lần 08/12: lệnh soạn từ nhật ký đọc cũ). Lời dặn trong memory không
# đủ, nên chốt nằm ở chính script chạy trên VPS: ref mới PHẢI chứa SHA đang chạy
# (dòng thật cuối cùng của nhật ký deploy staging), trừ khi cố ý đè bằng
# STAGING_CHO_DE=1 — khi đó in cảnh báo và ghi một dòng '#' vào nhật ký.
#
# Nhật ký: mỗi lần deploy XONG một dòng, tab ngăn:
#   ngày giờ · nguồn ("nhánh/tag X" | "PR #N") · `git log --oneline` · SHA đủ
# Dòng trước 08/12 thiếu cột 4 → lấy SHA ngắn đầu cột 3. Dòng '#' là ghi chú
# (lần đè), không phải bản đang chạy.

# kiem_khong_de_staging NHAT_KY SHA_MOI REF — thoát 1 (qua `dung`) nếu SHA_MOI
# không chứa bản đang chạy. Đứng trong checkout staging (có remote origin).
kiem_khong_de_staging() {
    local nhat_ky="$1" sha_moi="$2" ref="$3"
    local dong luc nguon cot3 cot4 ma cu="" goi_y nhanh_gop
    dong="$( { grep -v -e '^#' -e '^[[:space:]]*$' "$nhat_ky" 2>/dev/null || true; } | tail -1)"
    if [ -z "$dong" ]; then
        xong "chưa có nhật ký deploy staging ($nhat_ky) — lần đầu, không có gì để đè"
        return 0
    fi
    IFS=$'\t' read -r luc nguon cot3 cot4 <<<"$dong"
    ma="${cot4:-${cot3%% *}}"

    if [ -z "$ma" ]; then
        canh "dòng cuối $nhat_ky không đọc được SHA: «$dong»"
    else
        cu="$(git rev-parse -q --verify "${ma}^{commit}" 2>/dev/null || true)"
        if [ -z "$cu" ]; then
            # Checkout staging có thể đã mất commit đó (gc) — xin lại origin theo SHA.
            git fetch -q origin "$ma" 2>/dev/null || true
            cu="$(git rev-parse -q --verify "${ma}^{commit}" 2>/dev/null || true)"
        fi
    fi

    if [ -n "$cu" ] && git merge-base --is-ancestor "$cu" "$sha_moi"; then
        xong "ref mới chứa bản đang chạy ($nguon @ ${cu:0:8}) — không đè"
        return 0
    fi

    if [ "${STAGING_CHO_DE:-0}" = "1" ]; then
        canh "════════════════════════════════════════════════════════════════════"
        canh "ĐÈ CÓ CHỦ Ý (STAGING_CHO_DE=1): staging đang chạy $nguon @ ${ma:0:8} (từ $luc)"
        canh "ref mới ${sha_moi:0:8} KHÔNG chứa bản đó — tính năng đang thử ở staging sẽ MẤT."
        canh "════════════════════════════════════════════════════════════════════"
        mkdir -p "$(dirname "$nhat_ky")" 2>/dev/null || true
        printf '# %s\tĐÈ CÓ CHỦ Ý\tđang chạy %s @ %s → mới %s @ %s\t%s\n' \
            "$(date '+%F %T')" "$nguon" "${ma:0:8}" "$ref" "${sha_moi:0:8}" "${USER:-?}" \
            >> "$nhat_ky" 2>/dev/null || true
        return 0
    fi

    if [ -z "$cu" ]; then  # không biết commit đang chạy → không in lệnh gộp (sẽ không chạy được)
        canh "không kiểm được: SHA «${ma:-trống}» ở dòng cuối $nhat_ky không có trong repo, kể cả origin."
        canh "Xem nhật ký, xác định bản đang chạy ($nguon, lúc $luc) rồi gộp; cố ý đè: STAGING_CHO_DE=1."
        dung "không kiểm được bản staging đang chạy — không deploy."
    fi
    case "$ref" in
        ''|*[!0-9]*) goi_y="git merge --no-ff origin/$ref" ;;
        *)           goi_y="git fetch origin pull/$ref/head && git merge --no-ff FETCH_HEAD" ;;
    esac
    nhanh_gop="gop-staging-$(date '+%d%m-%H%M')"
    canh "Staging đang chạy: $nguon @ ${cu:0:8} (deploy lúc $luc)."
    canh "Ref mới $ref @ ${sha_moi:0:8} KHÔNG chứa bản đó → lên là MẤT tính năng đang thử."
    canh "Gộp trên máy dev rồi deploy nhánh gộp:"
    canh "    git fetch origin"
    canh "    git checkout -b $nhanh_gop $cu"
    canh "    $goi_y"
    canh "    git push -u origin $nhanh_gop"
    canh "Cố ý bỏ bản đang chạy: thêm STAGING_CHO_DE=1 trước lệnh (ghi vào nhật ký)."
    dung "ref mới không chứa bản staging đang chạy — không deploy."
}
