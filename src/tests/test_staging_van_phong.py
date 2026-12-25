"""Staging kiểu `van-phong` (25/12/2026) — máy riêng, nối VPS bằng WireGuard.

Chạy script THẬT với docker / rsync / curl / ip giả. Thứ phải giữ:

1. Kiểu máy đọc từ .env.staging; nhầm máy hay phơi cổng ra ngoài thì dừng.
2. Bản sao lưu kéo về là dữ liệu CHƯA CHE: script thoát kiểu gì cũng phải mất.
3. Sổ migration lấy theo bản sao lưu, không đoán theo nhánh main.
4. staging-chuyen-may.sh chạm Caddy của phòng khám: chốt hỏng thì chưa đụng gì,
   đổi xong mà prod/staging không mở được thì tự trả lại đích cũ.

Thử với WireGuard + rrsync thật: scripts/tests/thu-may-van-phong.sh (chạy tay).
"""

from __future__ import annotations

import gzip
import hashlib
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

import pytest

from tests.test_gio_kham_deploy import _dong_ho_gia
from tests.test_staging_bootstrap_safety import REPO, _env_hop_le, _ghi_env, _goi_lib

VAN_PHONG = {"STAGING_KIEU": "van-phong", "CADDY_BIND_ADDRESS": "10.77.0.2"}
VPS = "clinicai-staging-cong:80"
MOI = "10.77.0.2:8080"


def _lenh_gia(bin_: Path, ten: str, than: str) -> None:
    bin_.mkdir(exist_ok=True)
    (bin_ / ten).write_text(f"#!/bin/bash\n{than}\n")
    (bin_ / ten).chmod(0o755)


def _moi_truong(tmp_path: Path, goc: Path, **them: str) -> dict[str, str]:
    bo = ("STAGING_", "BAN_SAO_", "SO_MIGRATION", "CADDY_", "CHO_PHEP_GIO_KHAM")
    sach = {k: v for k, v in os.environ.items() if not k.startswith(bo)}
    return {
        **sach,
        "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
        "HOME": str(tmp_path / "nha"),
        "STAGING_DIR": str(goc),
        "PROD_DIR": str(tmp_path / "prod"),
        "PROD_DEPLOY_LOCK": str(tmp_path / "prod.lock"),
        "STAGING_DEPLOY_LOCK": str(tmp_path / "stg.lock"),
        "STG_SITE_NGHI": "0",
        "S": str(tmp_path / "s"),
        **them,
    }


def _chep_scripts(tmp_path: Path) -> Path:
    goc = tmp_path / "stg"
    shutil.copytree(REPO / "scripts" / "lib", goc / "scripts" / "lib")
    for f in (REPO / "scripts").glob("staging-*"):
        shutil.copy(f, goc / "scripts" / f.name)
    shutil.copy(REPO / "scripts" / "sinh-khoa-supabase.py", goc / "scripts")
    (goc / "caddy").mkdir()
    shutil.copy(REPO / "caddy" / "staging-tren-prod.caddy.mau", goc / "caddy")
    (tmp_path / "s").mkdir()
    (tmp_path / "nha").mkdir()
    return goc


# ── 1. Kiểu máy ──────────────────────────────────────────────────────────────


class TestKieuMay:
    def test_khong_dat_bien_thi_doc_tu_env(self, tmp_path: Path) -> None:
        ham = 'kiem_env_staging && echo "KIEU=$STAGING_KIEU $(dia_chi_web_staging)"'
        env = {**_env_hop_le(), **VAN_PHONG, "CADDY_HTTP_PORT": "8080"}
        r = _goi_lib(tmp_path, ham, env, {"STAGING_KIEU": ""})
        assert r.returncode == 0, r.stderr
        assert "KIEU=van-phong 10.77.0.2:8080" in r.stdout

    def test_kieu_chung_kiem_web_o_localhost(self, tmp_path: Path) -> None:
        for bind in ("127.0.0.1", "0.0.0.0", ""):
            env = {
                **_env_hop_le(),
                "CADDY_BIND_ADDRESS": bind,
                "CADDY_HTTP_PORT": "8080",
            }
            r = _goi_lib(tmp_path, "dia_chi_web_staging", env)
            assert r.stdout.strip() == "127.0.0.1:8080"

    @pytest.mark.parametrize("kieu", ["van-phong", "chung"])
    def test_chay_nham_may_thi_dung(self, tmp_path: Path, kieu: str) -> None:
        env = _env_hop_le() if kieu == "van-phong" else {**_env_hop_le(), **VAN_PHONG}
        r = _goi_lib(
            tmp_path, "kiem_env_staging && echo QUA", env, {"STAGING_KIEU": kieu}
        )
        assert r.returncode != 0
        assert "nhầm máy" in r.stderr

    def test_kieu_rieng_da_bo(self, tmp_path: Path) -> None:
        r = _goi_lib(tmp_path, "kiem_ten_staging", them={"STAGING_KIEU": "rieng"})
        assert r.returncode != 0

    @pytest.mark.parametrize(
        "dia_chi",
        ["0.0.0.0", "", "222.255.214.133", "10.77.0.256", "172.32.0.1", "10.77.0.2 x"],
    )
    def test_khong_phoi_ban_thu_ra_ngoai(self, tmp_path: Path, dia_chi: str) -> None:
        env = {**_env_hop_le(), **VAN_PHONG, "CADDY_BIND_ADDRESS": dia_chi}
        r = _goi_lib(tmp_path, "kiem_env_staging && echo QUA", env)
        assert r.returncode != 0
        assert "CADDY_BIND_ADDRESS" in r.stderr

    def test_wireguard_chua_len_thi_noi_ro(self, tmp_path: Path) -> None:
        _lenh_gia(tmp_path / "bin", "ip", 'echo "3: wg0 inet 10.77.0.20/24 scope"')
        path = f"{tmp_path / 'bin'}:{os.environ['PATH']}"
        env = {**_env_hop_le(), **VAN_PHONG}
        r = _goi_lib(tmp_path, "kiem_dia_chi_noi 10.77.0.2", env, {"PATH": path})
        assert r.returncode != 0
        assert "WireGuard" in r.stderr
        r = _goi_lib(tmp_path, "kiem_dia_chi_noi 10.77.0.20", env, {"PATH": path})
        assert r.returncode == 0, r.stderr


# ── 2 + 3. Nạp bản sao lưu ───────────────────────────────────────────────────

DOCKER_NAP = r"""
echo "docker $*" >> "$S/docker.log"
case "$*" in
  "inspect clinicai_db") exit 1 ;;
  "inspect -f"*compose.project*) echo clinicai_stg_db ;;
  "inspect -f"*Networks*) echo "clinicai_stg_db_supabase " ;;
  exec*to_regclass*) echo t ;;
  exec*"FROM patient"*) echo "5 0 0 3 2 1" ;;
  exec*single-transaction*)
      ls "$HOME/.local/state/clinicai-ban-sao-chua-che" > "$S/luc-nap.txt"
      cat > "$S/nap.sql"
      [ ! -f "$S/ngu" ] || { touch "$S/dang-nap"; sleep 3; } ;;
  "exec -i"*) case "$*" in *" -c "*|*-tAc*) ;; *) cat > /dev/null ;; esac ;;
esac
exit 0
"""

RSYNC_GIA = r"""
echo "rsync $*" >> "$S/rsync.log"
if [ "$1" = "--list-only" ]; then
  for f in "$S"/kho/*; do echo "-rw-------  1,234 2026/12/25 02:15:01 ${f##*/}"; done
  exit 0
fi
dich="${@: -1}"
for a in "$@"; do
  case "$a" in vps-sao-luu:/*) cp "$S/kho/${a##*/}" "$dich" || exit 23 ;; esac
done
"""


def _ban_sao(kho: Path, moc: str, so: list[str] | None, dem: int | None = None) -> str:
    """Một bộ sao lưu giả (public + _auth + manifest). ``so=None``: manifest cũ."""
    ten = f"clinicai_production_clinicai-db_{moc}"
    tep = {}
    for duoi in ("", "_auth"):
        p = kho / f"{ten}{duoi}.sql.gz"
        p.write_bytes(gzip.compress(f"-- {ten}{duoi}\n".encode()))
        tep[duoi] = hashlib.sha256(p.read_bytes()).hexdigest()
    dong = [f"archive_sha256={tep['']}", f"auth_sha256={tep['_auth']}"]
    if so is not None:
        dong += [
            f"migration_count={len(so) if dem is None else dem}",
            f"migrations={','.join(so)}",
        ]
    (kho / f"{ten}.sql.gz.manifest").write_text("\n".join(dong) + "\n")
    return ten


SO = [f"202612010000{i:02d}" for i in range(60)]


@pytest.fixture
def nap(tmp_path: Path) -> Path:
    goc = _chep_scripts(tmp_path)
    _ghi_env(goc, {**_env_hop_le(), **VAN_PHONG, "BAN_SAO_SSH": "vps-sao-luu"})
    (goc / "supabase" / "migrations").mkdir(parents=True)
    for m in (
        "20261019100000_harden_public_function_acl",
        "20261019120000_restrict_stock_postgrest_reads",
    ):
        (goc / "supabase" / "migrations" / f"{m}.sql").write_text("SELECT 1;\n")
    ap = goc / "scripts" / "apply-pending-migrations.sh"
    ap.write_text("#!/bin/sh\nexit 0\n")
    ap.chmod(0o755)
    (tmp_path / "s" / "kho").mkdir()
    _lenh_gia(tmp_path / "bin", "docker", DOCKER_NAP)
    _lenh_gia(tmp_path / "bin", "rsync", RSYNC_GIA)
    _lenh_gia(tmp_path / "bin", "ssh", 'echo "ssh $*" >> "$S/ssh.log"; exit 1')
    return goc


def _chay_nap(
    tmp_path: Path, goc: Path, **them: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(goc / "scripts" / "staging-nap-ban-sao.sh")],
        capture_output=True,
        text=True,
        env=_moi_truong(tmp_path, goc, **them),
    )


def _con_ban_chua_che(tmp_path: Path) -> list[Path]:
    return list((tmp_path / "nha").rglob("clinicai_production_*"))


class TestNapBanSao:
    def test_keo_ban_moi_nhat_du_bo_va_xoa_sau_khi_nap(
        self, tmp_path: Path, nap: Path
    ) -> None:
        kho = tmp_path / "s" / "kho"
        _ban_sao(kho, "20261224_021501", ["1"] * 60)
        dung = _ban_sao(kho, "20261225_021501", SO)
        # Bộ đang ghi dở (chưa có manifest) và tệp Notion đi kèm: không được chọn.
        (kho / "clinicai_production_clinicai-db_20261225_033001.sql.gz").write_text("x")
        (kho / f"{dung}_lich_su_notion.sql.gz").write_text("x")
        # Bản chưa che sót lại từ một lần mất điện.
        sot = tmp_path / "nha/.local/state/clinicai-ban-sao-chua-che"
        sot.mkdir(parents=True)
        (sot / "clinicai_production_x_20261220_021501.sql.gz").write_text("sót")

        r = _chay_nap(tmp_path, nap)

        assert r.returncode == 0, r.stderr
        assert (tmp_path / "s" / "luc-nap.txt").read_text().split() == sorted(
            [f"{dung}.sql.gz", f"{dung}.sql.gz.manifest", f"{dung}_auth.sql.gz"]
        )
        assert _con_ban_chua_che(tmp_path) == []
        # Khoá `rrsync -ro` chỉ cho rsync: gọi ssh trần là bị từ chối.
        assert not (tmp_path / "s" / "ssh.log").exists()

    def test_so_migration_lay_theo_ban_sao(self, tmp_path: Path, nap: Path) -> None:
        _ban_sao(tmp_path / "s" / "kho", "20261225_021501", SO)
        r = _chay_nap(tmp_path, nap)
        assert r.returncode == 0, r.stderr
        assert "60 migration (nguồn: theo-ban-sao)" in r.stdout
        sql = (tmp_path / "s" / "nap.sql").read_text()
        assert sql.count("INSERT INTO supabase_migrations.schema_migrations") == 60
        assert f"VALUES ('{SO[-1]}'" in sql

    def test_so_thieu_dong_thi_khong_nap(self, tmp_path: Path, nap: Path) -> None:
        _ban_sao(tmp_path / "s" / "kho", "20261225_021501", SO, dem=61)
        r = _chay_nap(tmp_path, nap)
        assert r.returncode != 0
        assert "không đủ số dòng" in r.stderr
        assert not (tmp_path / "s" / "nap.sql").exists()
        assert _con_ban_chua_che(tmp_path) == []

    def test_manifest_cu_khong_co_so_thi_doan_theo_git(
        self, tmp_path: Path, nap: Path
    ) -> None:
        _ban_sao(tmp_path / "s" / "kho", "20261225_021501", None)
        _lenh_gia(
            tmp_path / "bin",
            "git",
            'case "$*" in *rev-list*) echo abc ;;'
            " *ls-tree*) for i in $(seq 10 70); do"
            ' echo "supabase/migrations/202612010000${i}_x.sql"; done ;; esac',
        )
        r = _chay_nap(tmp_path, nap)
        assert r.returncode == 0, r.stderr
        assert "nguồn: theo-git" in r.stdout

    def test_tep_sai_ma_thi_dung_va_van_xoa(self, tmp_path: Path, nap: Path) -> None:
        kho = tmp_path / "s" / "kho"
        ten = _ban_sao(kho, "20261225_021501", SO)
        (kho / f"{ten}.sql.gz").write_bytes(gzip.compress(b"hong"))
        r = _chay_nap(tmp_path, nap)
        assert r.returncode != 0
        assert "sai sha256" in r.stderr
        assert _con_ban_chua_che(tmp_path) == []

    def test_bi_tat_giua_chung_van_xoa_va_khong_chay_tiep(
        self, tmp_path: Path, nap: Path
    ) -> None:
        _ban_sao(tmp_path / "s" / "kho", "20261225_021501", SO)
        (tmp_path / "s" / "ngu").touch()
        p = subprocess.Popen(
            ["bash", str(nap / "scripts" / "staging-nap-ban-sao.sh")],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=_moi_truong(tmp_path, nap),
        )
        for _ in range(200):
            if (tmp_path / "s" / "dang-nap").exists():
                break
            time.sleep(0.05)
        assert _con_ban_chua_che(tmp_path) != []
        p.send_signal(signal.SIGTERM)
        ra, _ = p.communicate(timeout=30)
        assert p.returncode == 143
        assert _con_ban_chua_che(tmp_path) == []
        assert not (tmp_path / "stg.lock").exists()
        assert "5/6" not in ra


# ── 4. Đổi đích trên Caddy prod ──────────────────────────────────────────────

DOCKER_CADDY = r"""
echo "docker $*" >> "$S/docker.log"
SITE="$PROD_DIR/caddy/them/staging.caddy"
moi() { grep -q "10.77.0.2:8080" "$SITE" 2>/dev/null; }
case "$*" in
  ps*dashboard-moi*) [ ! -f "$S/co-ban-tam" ] || echo tam ;;
  ps*service=caddy*) echo caddyprod ;;
  "inspect -f"*compose.project*) echo clinicai_stg_db ;;
  "inspect -f"*Health*)
      if [ -f "$S/moi-khong-khoe" ] && moi; then echo unhealthy
      else echo healthy; fi ;;
  "inspect -f"*Networks*) echo "clinicai_staging_edge " ;;
  *"exec caddyprod wget"*) [ ! -f "$S/dich-tat" ] ;;
  *"test -S"*) [ -f "$S/co-socket" ] ;;
  *"caddy validate"*) if [ -f "$S/validate-hong" ] && moi; then exit 1; fi ;;
  *"cat /etc/caddy/Caddyfile"*) echo "# Caddyfile prod" ;;
esac
"""

CURL_GIA = r"""
SITE="$PROD_DIR/caddy/them/staging.caddy"
url="${@: -1}"
if [ -f "$S/prod-hong" ] && grep -q "10.77.0.2:8080" "$SITE" \
    && [ "$url" = "https://prod.example/login" ]
then printf 502; else printf 200; fi
"""


@pytest.fixture
def caddy(tmp_path: Path) -> Path:
    goc = _chep_scripts(tmp_path)
    _ghi_env(goc, _env_hop_le())
    them = tmp_path / "prod" / "caddy" / "them"
    them.mkdir(parents=True)
    (tmp_path / "prod" / ".env.prod").write_text("SITE_ADDRESS=prod.example\n")
    # Site đang chạy trên VPS hôm nay: lời giải thích cũ, phần có nghĩa như mẫu.
    mau = (REPO / "caddy" / "staging-tren-prod.caddy.mau").read_text()
    than = "".join(
        d for d in mau.splitlines(keepends=True) if not d.startswith("#")
    ).replace("__STAGING_TEN_MIEN__", "staging.dr4women.io.vn")
    (them / "staging.caddy").write_text(
        "# mẫu đời cũ\n" + than.replace("__STAGING_DICH__", VPS)
    )
    _lenh_gia(tmp_path / "bin", "docker", DOCKER_CADDY)
    _lenh_gia(tmp_path / "bin", "curl", CURL_GIA)
    return goc


def _chuyen(
    tmp_path: Path, goc: Path, *doi: str, gio: tuple[int, int] = (3, 9), **them: str
) -> subprocess.CompletedProcess[str]:
    env = _moi_truong(tmp_path, goc, **them)
    env["PATH"] = f"{tmp_path / 'bin'}:{_dong_ho_gia(tmp_path, *gio)}"
    return subprocess.run(
        ["bash", str(goc / "scripts" / "staging-chuyen-may.sh"), *doi],
        capture_output=True,
        text=True,
        env=env,
    )


def _dich(tmp_path: Path) -> str:
    site = tmp_path / "prod" / "caddy" / "them" / "staging.caddy"
    return next(
        d.split()[1]
        for d in site.read_text().splitlines()
        if d.strip().startswith("reverse_proxy")
    )


def _dem(tmp_path: Path, chu: str) -> int:
    log = tmp_path / "s" / "docker.log"
    return log.read_text().count(chu) if log.exists() else 0


class TestChuyenMay:
    def test_khong_tham_so_chi_xem(self, tmp_path: Path, caddy: Path) -> None:
        r = _chuyen(tmp_path, caddy, gio=(3, 20))
        assert r.returncode == 0, r.stderr
        assert VPS in r.stdout
        assert not (tmp_path / "s" / "docker.log").exists()

    def test_sang_van_phong_roi_quay_ve(self, tmp_path: Path, caddy: Path) -> None:
        r = _chuyen(tmp_path, caddy, "van-phong")
        assert r.returncode == 0, r.stderr
        assert _dich(tmp_path) == MOI
        assert _dem(tmp_path, "docker restart caddyprod") == 1
        r = _chuyen(tmp_path, caddy, "vps")
        assert r.returncode == 0, r.stderr
        assert _dich(tmp_path) == VPS

    def test_co_cong_doi_cau_hinh_thi_khong_khoi_dong_lai(
        self, tmp_path: Path, caddy: Path
    ) -> None:
        (tmp_path / "s" / "co-socket").touch()
        r = _chuyen(tmp_path, caddy, "van-phong")
        assert r.returncode == 0, r.stderr
        assert _dem(tmp_path, "caddy reload") == 1
        assert _dem(tmp_path, "docker restart") == 0

    def test_dang_tro_dung_thi_khong_dung_caddy(
        self, tmp_path: Path, caddy: Path
    ) -> None:
        r = _chuyen(tmp_path, caddy, "vps")
        assert r.returncode == 0, r.stderr
        assert _dem(tmp_path, "docker restart") + _dem(tmp_path, "caddy reload") == 0

    @pytest.mark.parametrize(
        ("co", "gio", "bao"),
        [
            ("dich-tat", (3, 9), "Chưa đổi gì"),
            ("co-ban-tam", (3, 9), "bản tạm"),
            ("../prod.lock", (3, 9), "prod đang deploy"),
            (None, (3, 20), "giờ khám"),
            (None, (7, 9), "giờ khám"),
        ],
    )
    def test_chot_hong_thi_chua_dung_gi(
        self,
        tmp_path: Path,
        caddy: Path,
        co: str | None,
        gio: tuple[int, int],
        bao: str,
    ) -> None:
        if co:
            (tmp_path / "s" / co).touch()
        r = _chuyen(tmp_path, caddy, "van-phong", gio=gio)
        assert r.returncode != 0
        assert bao in r.stderr
        assert _dich(tmp_path) == VPS
        assert _dem(tmp_path, "docker restart") + _dem(tmp_path, "caddy reload") == 0

    def test_dich_cong_khai_bi_tu_choi(self, tmp_path: Path, caddy: Path) -> None:
        for dich in ("8.8.8.8:8080", "10.77.0.2", "10.77.0.2:8080/x"):
            r = _chuyen(tmp_path, caddy, "van-phong", STAGING_DICH_VAN_PHONG=dich)
            assert r.returncode != 0
        assert _dich(tmp_path) == VPS

    def test_cau_hinh_khong_hop_le_thi_caddy_khong_bi_dung(
        self, tmp_path: Path, caddy: Path
    ) -> None:
        (tmp_path / "s" / "validate-hong").touch()
        r = _chuyen(tmp_path, caddy, "van-phong")
        assert r.returncode != 0
        assert _dich(tmp_path) == VPS
        assert _dem(tmp_path, "docker restart") == 0

    @pytest.mark.parametrize("co", ["moi-khong-khoe", "prod-hong"])
    def test_doi_xong_ma_hong_thi_tu_tra_lai(
        self, tmp_path: Path, caddy: Path, co: str
    ) -> None:
        (tmp_path / "s" / co).touch()
        r = _chuyen(tmp_path, caddy, "van-phong")
        assert r.returncode != 0
        assert "đã trả lại" in r.stderr
        assert _dich(tmp_path) == VPS
        # Lần hai là nạp lại site CŨ: trả tệp mà không nạp thì Caddy vẫn chạy site hỏng.
        assert _dem(tmp_path, "docker restart caddyprod") == 2


# ── Dựng lần đầu ─────────────────────────────────────────────────────────────


def _dung_lan_dau(
    tmp_path: Path, goc: Path, **them: str
) -> subprocess.CompletedProcess[str]:
    (goc / "scripts" / "staging-nap-ban-sao.sh").write_text("#!/bin/sh\n")
    (goc / "scripts" / "deploy-staging.sh").write_text("#!/bin/sh\n")
    for f in ("staging-nap-ban-sao.sh", "deploy-staging.sh"):
        (goc / "scripts" / f).chmod(0o755)
    return subprocess.run(
        ["bash", str(goc / "scripts" / "staging-dung-lan-dau.sh"), "--da-clone"],
        capture_output=True,
        text=True,
        env=_moi_truong(
            tmp_path,
            goc,
            BO_HEN_GIO="1",
            STG_RAM_TOI_THIEU_MB="0",
            STG_DIA_TOI_THIEU_GB="0",
            STAGING_DATA=str(tmp_path / "du-lieu"),
            **them,
        ),
    )


class TestDungLanDau:
    def test_van_phong_sinh_env_dung_kieu(self, tmp_path: Path, caddy: Path) -> None:
        (caddy / ".env.staging").unlink()
        shutil.rmtree(tmp_path / "prod")
        _lenh_gia(tmp_path / "bin", "ip", 'echo "3: wg0 inet 10.77.0.2/24 scope"')
        dat = {
            "STAGING_KIEU": "van-phong",
            "STAGING_DIA_CHI_NOI": "10.77.0.2",
            "BAN_SAO_SSH": "vps-sao-luu",
            "KET_QUA_VIDEO_UPLOAD_ENABLED": "true",
        }
        r = _dung_lan_dau(tmp_path, caddy, **dat)
        assert r.returncode == 0, r.stderr
        env = dict(
            d.split("=", 1)
            for d in (caddy / ".env.staging").read_text().splitlines()
            if "=" in d and not d.startswith("#")
        )
        assert env["STAGING_KIEU"] == "van-phong"
        assert env["CADDY_BIND_ADDRESS"] == "10.77.0.2"
        assert env["SITE_ADDRESS"] == ":80"
        assert env["BAN_SAO_SSH"] == "vps-sao-luu"
        assert env["KET_QUA_VIDEO_UPLOAD_ENABLED"] == "true"
        # Hai bản staging cùng đọc một thư mục Drive thử là giành tệp của nhau.
        assert "GOOGLE_DRIVE_SA_KEY_FILE" not in env
        assert "CHƯA trỏ sang đây" in r.stdout

        # Chạy lại không cần nhắc biến nào: mọi thứ đã nằm trong .env.staging.
        r = _dung_lan_dau(tmp_path, caddy)
        assert r.returncode == 0, r.stderr
        assert "Kiểu van-phong" in r.stdout

    def test_van_phong_thieu_nguon_ban_sao_thi_dung(
        self, tmp_path: Path, caddy: Path
    ) -> None:
        (caddy / ".env.staging").unlink()
        _lenh_gia(tmp_path / "bin", "ip", 'echo "3: wg0 inet 10.77.0.2/24 scope"')
        r = _dung_lan_dau(
            tmp_path, caddy, STAGING_KIEU="van-phong", STAGING_DIA_CHI_NOI="10.77.0.2"
        )
        assert r.returncode != 0
        assert "BAN_SAO_SSH" in r.stderr

    def test_dung_lai_tren_vps_khong_keo_ten_mien_ve(
        self, tmp_path: Path, caddy: Path
    ) -> None:
        assert _chuyen(tmp_path, caddy, "van-phong").returncode == 0
        truoc = _dem(tmp_path, "docker restart")
        r = _dung_lan_dau(tmp_path, caddy)
        assert r.returncode == 0, r.stderr
        assert "giữ nguyên" in r.stderr
        assert _dich(tmp_path) == MOI
        assert _dem(tmp_path, "docker restart") == truoc


def test_bo_dem_database_dat_duoc_qua_bien() -> None:
    sb = (REPO / "docker-compose.supabase.staging.yml").read_text(encoding="utf-8")
    assert "shared_buffers=${STG_DB_SHARED_BUFFERS:-64MB}" in sb
