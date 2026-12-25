"""Deploy không gián đoạn (scripts/lib/xanh-lam.sh) — chạy đúng tệp bash thật với
`docker` giả ghi lại từng lệnh.

Canh những chỗ hỏng là nhân viên thấy ngay: chuyển khách sang bản chưa khoẻ, bỏ bản
mới mà không kéo khách về, reload "thành công" nhưng không đổi đích, mất ảnh cũ nên
không lùi được. Bản thử bằng Docker + Caddy thật: scripts/tests/thu-xanh-lam.sh.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
LIB = REPO / "scripts" / "lib" / "xanh-lam.sh"
DEPLOY = (REPO / "scripts" / "deploy-backend.sh").read_text(encoding="utf-8")

# `$GIA/hong-<tên>` có mặt = hỏng ở chỗ ấy. `$GIA/khoe-<service>` = số lần còn khoẻ.
DOCKER_GIA = r"""#!/bin/bash
lenh="$*"  # chuỗi thường: `${*##…}` cắt trên TỪNG tham số
echo "$lenh" >> "$GIA/log"
case "$lenh" in
  *"ps -q "*) echo "cid-${lenh##* }" ;;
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
  *"caddy reload"*) [ ! -e "$GIA/hong-reload" ] ;;
  *"wget"*) [ ! -e "$GIA/hong-login" ] ;;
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

    def __call__(self, lenh: str, **env: str) -> subprocess.CompletedProcess[str]:
        kich_ban = f"""
        set -euo pipefail
        env_value() {{ :; }}
        COMPOSE=(docker compose); PREVIOUS_RELEASE="$GIA/truoc"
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


@pytest.fixture
def chay(tmp_path: Path) -> Chay:
    return Chay(tmp_path)


def _da_don(chay: Chay) -> bool:
    return any("rm -sf dashboard-moi api-moi" in d for d in chay.log()[-4:])


def test_ban_moi_tot_thi_khach_sang_ban_tam(chay: Chay) -> None:
    r = chay("xl_len_ban_tam")
    assert r.returncode == 0, r.stderr
    assert chay.dich() == ["dashboard-moi"]
    # Bản tạm đang phục vụ khách: không được xoá ở bước này.
    assert not _da_don(chay)


@pytest.mark.parametrize("cho", ["api-moi", "dashboard-moi", "login"])
def test_ban_moi_khong_khoe_thi_khach_khong_bi_dong_toi(chay: Chay, cho: str) -> None:
    chay.hong(cho)
    r = chay("xl_len_ban_tam")
    assert r.returncode == 1
    assert chay.dich() == []
    assert _da_don(chay)
    # Thẻ ảnh trả về bản đang chạy — không thì lần `up` sau dựng nhầm bản bị loại.
    assert "tag sha256:api-cu clinicai-api:prod" in chay.log()
    assert "tag sha256:dash-cu clinicai-dashboard:prod" in chay.log()


def test_hong_khi_dang_co_khach_thi_keo_khach_ve_roi_moi_xoa(chay: Chay) -> None:
    # Khoẻ đúng một lần (lúc chờ lên), rồi hỏng trong lúc theo dõi.
    (chay.goc / "khoe-dashboard-moi").write_text("1")
    r = chay("xl_len_ban_tam", XL_NGAM_GIAY="5", XL_THAO_GIAY="77")
    assert r.returncode == 1
    assert chay.dich() == ["dashboard-moi", "dashboard"]
    log = chay.log()
    ve = max(i for i, d in enumerate(log) if "caddy reload" in d)
    xoa = max(i for i, d in enumerate(log) if "rm -sf dashboard-moi" in d)
    # Kéo khách về → chờ người đang lưu dở ở bản tạm xong → mới xoá. Thử thật
    # 25/12: xoá ngay là 502 cho đúng những request đang dở.
    assert ve < log.index("sleep 77") < xoa


def test_nguoi_bam_dung_luc_theo_doi_thi_ve_ban_cu(chay: Chay) -> None:
    r = chay("(command sleep 1; kill -INT $$) & xl_len_ban_tam", XL_NGAM_GIAY="4")
    assert r.returncode == 1
    assert "người bấm dừng" in r.stderr
    assert chay.dich() == ["dashboard-moi", "dashboard"]


def test_reload_khong_doi_dich_thi_khong_bao_thanh_cong(chay: Chay) -> None:
    chay.hong("adapt")
    r = chay('xl_chuyen dashboard-moi "$PREVIOUS_RELEASE/caddy/Caddyfile"')
    assert r.returncode == 1
    assert chay.dich() == []


def test_khong_keo_ve_duoc_thi_giu_ban_tam(chay: Chay) -> None:
    chay.hong("reload")
    r = chay('xl_ve_ban_chinh "$PREVIOUS_RELEASE"')
    assert r.returncode == 1
    assert not any("rm -sf" in d for d in chay.log())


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
    assert not any("up -d" in d or "rm -sf" in d for d in chay.log())


def test_du_dieu_kien_thi_qua(chay: Chay) -> None:
    assert chay("xl_kiem_truoc").returncode == 0


def test_mac_dinh_la_kieu_thuong() -> None:
    assert 'KIEU="${DEPLOY_KIEU:-$(env_value DEPLOY_KIEU)}"' in DEPLOY
    assert 'KIEU="${KIEU:-thuong}"' in DEPLOY


def test_anh_cu_duoc_giu_the_truoc_khi_dung_anh_moi() -> None:
    # Kho ảnh containerd xoá ảnh khi mất thẻ cuối: không giữ thẻ là rollback hỏng.
    giu = DEPLOY.index('"clinicai-api:${TAG}-truoc"')
    assert DEPLOY.index("OLD_API=") < giu < DEPLOY.index('"${COMPOSE[@]}" build')


def test_khach_sang_ban_tam_truoc_khi_dung_ban_chinh() -> None:
    sang = DEPLOY.index("xl_len_ban_tam || exit 1")
    assert sang < DEPLOY.index('"${COMPOSE[@]}" up -d || UP_OK=0')
    # Chỉ về bản chính SAU khối rollback (bản chính đã khoẻ).
    assert DEPLOY.index("rollback health verified") < DEPLOY.index(
        'xl_ve_ban_chinh "$REPO"'
    )


def test_lui_ban_khong_dung_lai_caddy() -> None:
    r = subprocess.run(
        ["bash", "-c", f'COMPOSE=(cau_hinh); cau_hinh() {{ printf "%s\\n" caddy api '
         f'dashboard su-kien api-moi dashboard-moi dozzle; }}; . "{LIB}"; '
         "xl_service_lui"],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    assert r.stdout.split() == ["api", "dashboard", "su-kien"]
