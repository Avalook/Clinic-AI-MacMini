"""Deploy không gián đoạn (scripts/lib/xanh-lam.sh) — chạy đúng tệp bash thật với
`docker` giả ghi lại từng lệnh.

Canh những chỗ hỏng là nhân viên thấy ngay: chuyển khách sang bản chưa khoẻ, bỏ bản
mới mà không kéo khách về, XOÁ bản tạm khi khách còn ở đó, reload "thành công" nhưng
không đổi đích, mất ảnh cũ nên không lùi được. Bản thử bằng Docker + Caddy thật:
scripts/tests/thu-xanh-lam.sh.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
LIB = REPO / "scripts" / "lib" / "xanh-lam.sh"
DEPLOY = (REPO / "scripts" / "deploy-backend.sh").read_text(encoding="utf-8")

# `$GIA/hong-<tên>` có mặt = hỏng ở chỗ ấy. `$GIA/khoe-<service>` = số lần còn khoẻ.
# `$GIA/tam-<service>` = container bản tạm đang có trên máy.
DOCKER_GIA = r"""#!/bin/bash
lenh="$*"  # chuỗi thường: `${*##…}` cắt trên TỪNG tham số
echo "$lenh" >> "$GIA/log"
case "$lenh" in
  "ps -aq "*) s="tam-${lenh##*service=}"; [ ! -e "$GIA/$s" ] || echo "$s" ;;
  "rm -f "*) rm -f "$GIA/${lenh##* }" ;;
  *"up -d --no-deps "*-moi) touch "$GIA/tam-${lenh##* }" ;;
  *"ps -q "*) echo "cid-${lenh##* }" ;;
  *".Mounts"*) echo "$GIA/truoc/caddy/Caddyfile" ;;
  "inspect "*)
    svc="${lenh##*cid-}"
    [ -e "$GIA/hong-$svc" ] && { echo unhealthy; exit 0; }
    if [ -e "$GIA/khoe-$svc" ]; then
      n=$(cat "$GIA/khoe-$svc"); echo $((n - 1)) > "$GIA/khoe-$svc"
      [ "$n" -gt 0 ] || { echo unhealthy; exit 0; }
    fi
    echo healthy ;;
  *"test -S"*) [ ! -e "$GIA/hong-socket" ] ;;
  *"caddy adapt"*)
    if [ -e "$GIA/hong-adapt" ]; then echo '"dial":"dashboard:3000"'; else
      d="${lenh#*DASHBOARD_DICH=}"; echo "\"dial\":\"${d%% *}:3000\""; fi ;;
  *"caddy reload"*)
    d="${lenh#*DASHBOARD_DICH=}"
    [ ! -e "$GIA/hong-reload" ] && [ ! -e "$GIA/hong-reload-${d%% *}" ] ;;
  *"caddy validate"*) [ ! -e "$GIA/hong-validate" ] ;;
  "restart "*) [ ! -e "$GIA/hong-restart" ] ;;
  *"config --services") printf '%s\n' caddy api dashboard su-kien api-moi dozzle ;;
  *"health/db"*) [ ! -e "$GIA/hong-db" ] ;;
  *"wget"*)
    [ ! -e "$GIA/hong-login" ] || exit 1
    # Kịch bản từng lần hỏi, ví dụ "110": tốt, tốt, trượt, rồi lặp lại ký tự cuối.
    [ -e "$GIA/login" ] || exit 0
    k=$(cat "$GIA/login"); [ "${#k}" -le 1 ] || echo "${k:1}" > "$GIA/login"
    [ "${k:0:1}" = 1 ] ;;
esac
"""


class Chay:
    def __init__(self, goc: Path) -> None:
        self.goc = goc
        self.truoc = goc / "truoc"
        (self.truoc / "caddy").mkdir(parents=True)
        (self.truoc / "caddy" / "Caddyfile").write_text("{$DASHBOARD_DICH:dashboard}")
        d = goc / "docker"
        d.write_text(DOCKER_GIA)
        d.chmod(0o755)

    def hong(self, *ten: str) -> None:
        for t in ten:
            (self.goc / f"hong-{t}").touch()

    def co_ban_tam(self) -> None:
        for s in ("api-moi", "dashboard-moi"):
            (self.goc / f"tam-{s}").touch()

    def ban_tam(self) -> list[str]:
        return sorted(p.name for p in self.goc.glob("tam-*"))

    def __call__(self, lenh: str, **env: str) -> subprocess.CompletedProcess[str]:
        kich_ban = f"""
        set -euo pipefail
        env_value() {{ :; }}
        COMPOSE=(docker compose); PROJECT=clinicai_prod; REPO="$GIA/truoc"
        PREVIOUS_RELEASE="$GIA/truoc"; KIEU="${{KIEU:-xanh-lam}}"
        OLD_API=sha256:api-cu; OLD_DASH=sha256:dash-cu; TAG=prod
        . "{LIB}"
        xl_du_ram() {{ return 0; }}
        sleep() {{ echo "sleep $1" >> "$GIA/log"; }}
        {lenh}
        """
        moi = {
            **os.environ,
            "PATH": f"{self.goc}:/usr/bin:/bin",
            "GIA": str(self.goc),
            "XL_NGAM_GIAY": "1",
            "XL_THAO_GIAY": "77",
            "XL_CHO_LAN": "2",
            **env,
        }
        return subprocess.run(
            ["bash", "-c", kich_ban],
            env=moi,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            # Như cửa sổ thật: nhóm tiến trình riêng, Ctrl-C còn nghe được. `ci-may.sh`
            # chạy test ở nền nên SIGINT bị tắt sẵn, mà bash không bật lại được.
            start_new_session=True,
            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
        )

    def log(self) -> list[str]:
        tep = self.goc / "log"
        return tep.read_text().splitlines() if tep.exists() else []

    def dich(self) -> list[str]:
        """Thứ tự các đích Caddy đã được chuyển sang."""
        return [
            m.group(1)
            for d in self.log()
            if "caddy reload" in d and (m := re.search(r"DASHBOARD_DICH=(\S+)", d))
        ]


HAI_BAN = ["tam-api-moi", "tam-dashboard-moi"]


@pytest.fixture
def chay(tmp_path: Path) -> Chay:
    return Chay(tmp_path)


def _khach_ve_roi_moi_xoa(log: list[str]) -> bool:
    """Kéo khách về → chờ người đang lưu dở ở bản tạm xong → mới xoá. Thử thật
    25/12: xoá ngay là 502 cho đúng những request đang dở."""
    ve = max(i for i, d in enumerate(log) if "caddy reload" in d or "restart " in d)
    xoa = min(i for i, d in enumerate(log) if d.startswith("rm -f tam-"))
    return ve < log.index("sleep 77") < xoa


def test_ban_moi_tot_thi_khach_sang_ban_tam(chay: Chay) -> None:
    r = chay("xl_len_ban_tam")
    assert r.returncode == 0, r.stderr
    assert chay.dich() == ["dashboard-moi"]
    # Bản tạm đang phục vụ khách: không được xoá ở bước này.
    assert chay.ban_tam() == HAI_BAN


def test_ban_moi_hong_khi_docker_van_bao_khoe_thi_ve_ban_cu(chay: Chay) -> None:
    """Docker phải hơn 60 giây mới đổi sang `unhealthy` (15s × 5) — không chờ nó."""
    (chay.goc / "login").write_text(
        "110"
    )  # thử trước khi chuyển + 1 vòng tốt, rồi hỏng
    r = chay("xl_len_ban_tam", XL_NGAM_GIAY="20")
    assert r.returncode == 1
    assert "khi đang có khách, trang đăng nhập bản mới không mở được" in r.stderr
    assert chay.dich() == ["dashboard-moi", "dashboard"]


def test_truot_dung_mot_lan_thi_khong_bo_ban_moi(chay: Chay) -> None:
    (chay.goc / "login").write_text("1101")
    r = chay("xl_len_ban_tam", XL_NGAM_GIAY="3")
    assert r.returncode == 0, r.stderr
    assert "trượt lần 1" in r.stdout  # lần trượt đã thật sự xảy ra
    assert chay.dich() == ["dashboard-moi"]


@pytest.mark.parametrize("cho", ["api-moi", "dashboard-moi", "login", "db"])
def test_ban_moi_khong_khoe_thi_khach_khong_bi_dong_toi(chay: Chay, cho: str) -> None:
    chay.hong(cho)
    r = chay("xl_len_ban_tam")
    assert r.returncode == 1
    assert chay.dich() == []
    assert chay.ban_tam() == []
    # Thẻ ảnh trả về bản đang chạy — không thì lần `up` sau dựng nhầm bản bị loại.
    assert "tag sha256:api-cu clinicai-api:prod" in chay.log()
    assert "tag sha256:dash-cu clinicai-dashboard:prod" in chay.log()


def test_hong_khi_dang_co_khach_thi_keo_khach_ve_roi_moi_xoa(chay: Chay) -> None:
    # Khoẻ đúng một lần (lúc chờ lên), rồi hỏng trong lúc theo dõi.
    (chay.goc / "khoe-dashboard-moi").write_text("1")
    r = chay("xl_len_ban_tam", XL_NGAM_GIAY="5")
    assert r.returncode == 1
    assert chay.dich() == ["dashboard-moi", "dashboard"]
    assert _khach_ve_roi_moi_xoa(chay.log())
    assert chay.ban_tam() == []


@pytest.mark.parametrize("tin_hieu", ["INT", "TERM", "HUP"])
def test_nguoi_bam_dung_luc_theo_doi_thi_ve_ban_cu(chay: Chay, tin_hieu: str) -> None:
    r = chay(
        f"(command sleep 1; kill -{tin_hieu} $$) & xl_len_ban_tam", XL_NGAM_GIAY="4"
    )
    assert r.returncode == 1
    assert "người bấm dừng" in r.stderr
    assert chay.dich() == ["dashboard-moi", "dashboard"]


def test_bam_ctrl_c_lan_hai_khong_cat_ngang_luc_quay_ve(chay: Chay) -> None:
    r = chay(
        'sleep() { echo "sleep $1" >> "$GIA/log"; '
        '[ "$1" != 77 ] || { command sleep 2; echo "du 77" >> "$GIA/log"; }; }; '
        "(command sleep 1; kill -INT 0; command sleep 1; kill -INT 0) & xl_len_ban_tam",
        XL_NGAM_GIAY="4",
    )
    assert r.returncode == 1
    log = chay.log()
    assert log.index("du 77") < log.index("rm -f tam-dashboard-moi")


def test_reload_khong_doi_dich_thi_khong_bao_thanh_cong(chay: Chay) -> None:
    chay.hong("adapt")
    r = chay('xl_chuyen dashboard-moi "$PREVIOUS_RELEASE/caddy/Caddyfile"')
    assert r.returncode == 1
    assert chay.dich() == []


# ── Chưa chắc khách đã về thì KHÔNG xoá bản tạm ─────────────────────────────


@pytest.mark.parametrize("cho", ["validate", "restart", "caddy"])
@pytest.mark.parametrize("lenh", ["xl_len_ban_tam", 'xl_ve_ban_chinh "$REPO"'])
def test_khong_chac_khach_da_ve_thi_giu_ban_tam(
    chay: Chay, lenh: str, cho: str
) -> None:
    if "ve_ban_chinh" in lenh:
        chay.co_ban_tam()
    chay.hong("reload-dashboard", cho)
    # Bản tạm khoẻ đúng một lần nên `xl_len_ban_tam` phải quay về giữa chừng.
    (chay.goc / "khoe-dashboard-moi").write_text("1")
    r = chay(lenh, XL_NGAM_GIAY="5")
    assert r.returncode == 1
    assert chay.ban_tam() == HAI_BAN
    assert "BẢN TẠM" in r.stderr.upper()
    # Tệp sắp nạp mà hỏng thì khởi động lại là chết luôn Caddy đang sống.
    da_khoi_dong_lai = any(d.startswith("restart ") for d in chay.log())
    assert da_khoi_dong_lai is (cho != "validate")


def test_reload_hong_thi_khoi_dong_lai_caddy_de_ve(chay: Chay) -> None:
    chay.co_ban_tam()
    chay.hong("reload")
    r = chay('xl_ve_ban_chinh "$REPO"')
    assert r.returncode == 0, r.stderr
    assert _khach_ve_roi_moi_xoa(chay.log())
    assert chay.ban_tam() == []


@pytest.mark.parametrize("kieu", ["thuong", "xanh-lam"])
def test_lan_truoc_dung_do_thi_dua_khach_ve_truoc_khi_don(
    chay: Chay, kieu: str
) -> None:
    chay.co_ban_tam()
    r = chay("xl_don_lan_truoc", KIEU=kieu)
    assert r.returncode == 0, r.stderr
    assert chay.dich() == ["dashboard"]
    assert _khach_ve_roi_moi_xoa(chay.log())


@pytest.mark.parametrize("cho", ["api", "dashboard"])
@pytest.mark.parametrize(("kieu", "ma"), [("thuong", 0), ("xanh-lam", 1)])
def test_lan_truoc_dung_do_ma_ban_chinh_hong_thi_giu_ban_tam(
    chay: Chay, cho: str, kieu: str, ma: int
) -> None:
    """Kiểu thường được đi tiếp để SỬA bản chính; xanh-lam thì dừng."""
    chay.co_ban_tam()
    chay.hong(cho)
    r = chay("xl_don_lan_truoc", KIEU=kieu)
    assert r.returncode == ma
    assert chay.dich() == []
    assert chay.ban_tam() == HAI_BAN


def test_khong_sot_gi_thi_khong_dung_toi_caddy(chay: Chay) -> None:
    assert chay("xl_don_lan_truoc", KIEU="thuong").returncode == 0
    assert not any("caddy" in d for d in chay.log())


def test_con_ban_tam_cu_thi_khong_dung_de_len(chay: Chay) -> None:
    chay.co_ban_tam()
    assert chay("xl_len_ban_tam").returncode == 1
    assert chay.ban_tam() == HAI_BAN
    assert not any("up -d" in d for d in chay.log())


# ── Điều kiện chạy, thứ tự trong deploy-backend.sh ──────────────────────────


@pytest.mark.parametrize(
    ("lenh", "cau"),
    [
        ("touch $GIA/hong-socket", "chưa mở cổng"),
        ("OLD_API=", "không có đủ bản đang chạy"),
        ("echo cu > $PREVIOUS_RELEASE/caddy/Caddyfile", "chưa hỗ trợ đổi đích"),
    ],
)
def test_thieu_dieu_kien_thi_dung_truoc_khi_lam(
    chay: Chay, lenh: str, cau: str
) -> None:
    r = chay(f"{lenh}; xl_kiem_truoc")
    assert r.returncode == 1
    assert cau in r.stderr
    assert not any("up -d" in d or "rm -f" in d for d in chay.log())


def test_du_dieu_kien_thi_qua(chay: Chay) -> None:
    assert chay("xl_kiem_truoc").returncode == 0


def test_mac_dinh_la_kieu_thuong() -> None:
    assert 'KIEU="${DEPLOY_KIEU:-$(env_value DEPLOY_KIEU)}"' in DEPLOY
    assert 'KIEU="${KIEU:-thuong}"' in DEPLOY


@pytest.mark.parametrize("tep", ["deploy-backend.sh", "deploy-staging.sh"])
def test_anh_cu_duoc_giu_the_truoc_khi_dung_anh_moi(tep: str) -> None:
    # Kho ảnh containerd xoá ảnh khi mất thẻ cuối: không giữ thẻ là rollback hỏng.
    ma = (REPO / "scripts" / tep).read_text(encoding="utf-8")
    giu = re.search(r'docker tag "\$OLD_API"\s+\S+-truoc', ma)
    dung = re.search(r'^\s*[^#\n]*(?:"\$\{COMPOSE\[@\]\}"|-p "\$\w+") build', ma, re.M)
    assert giu and dung
    assert ma.index("OLD_API=") < giu.start() < dung.start()


def test_thu_tu_trong_script_deploy() -> None:
    sang = DEPLOY.index("xl_len_ban_tam || exit 1")
    assert DEPLOY.index("xl_don_lan_truoc") < DEPLOY.index('"${COMPOSE[@]}" build')
    assert sang < DEPLOY.index('"${COMPOSE[@]}" up -d || UP_OK=0')
    # Chỉ về bản chính SAU khối rollback (bản chính đã khoẻ).
    ve = DEPLOY.index('xl_ve_ban_chinh "$REPO"')
    assert DEPLOY.index("rollback health verified") < ve
    # Khách chưa về được thì mốc "prod đang chạy bản nào" vẫn phải ghi trước khi thoát:
    # thiếu mốc, lần sau lùi nhầm bản và cổng chặn đè tính sai.
    thoat = DEPLOY.index("exit 6")
    assert ve < DEPLOY.index('mv "${ACTIVE_STATE_FILE}.tmp"') < thoat
    assert ve < DEPLOY.index('mv "${OPS_DIR_DA_GIAI}/deploy-status.json.tmp"') < thoat
    assert "exit" not in DEPLOY[ve : DEPLOY.index('mv "${ACTIVE_STATE_FILE}.tmp"')]


@pytest.mark.parametrize("caddy_hong", [False, True])
def test_lui_ban_chi_dung_lai_caddy_khi_no_hong(chay: Chay, caddy_hong: bool) -> None:
    if caddy_hong:
        chay.hong("caddy")
    assert chay("xl_up_lui").returncode == 0
    up = [d for d in chay.log() if "up -d" in d]
    assert up[0].endswith("--no-deps api dashboard su-kien")
    assert up[1:] == (
        ["compose up -d --no-deps --force-recreate caddy"] if caddy_hong else []
    )


def test_mat_man_hinh_giua_chung_khong_giet_script(chay: Chay) -> None:
    """SSH đứt lúc bản chính đang thay dở: `echo` hỏng không được làm `set -e` thoát."""
    r = chay(
        "{ xl_giu_dong_ra $GIA/ra.log; echo mot; command sleep 0.5; echo hai;"
        " command sleep 0.2; echo ba; touch $GIA/xong; command sleep 0.5; } | head -1"
    )
    assert r.stdout == "mot\n"
    assert (chay.goc / "xong").exists()
    assert (chay.goc / "ra.log").read_text().split() == ["mot", "hai", "ba"]
