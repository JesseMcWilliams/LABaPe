"""The API and worker run as the host's service user (plan: Planning_Root-Image.md): the entrypoint, the image,
the compose file, setup.sh and the update agent agree on the LABAPE_UID, LABAPE_GID and LABAPE_EXTRA_GIDS keys."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONTAINER = ROOT / "container"


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_the_image_starts_through_the_entrypoint_and_keeps_pings_capability():
    docker = text(CONTAINER / "Dockerfile")
    assert 'ENTRYPOINT ["/opt/labape/entrypoint.sh"]' in docker
    assert "COPY container/entrypoint.sh /opt/labape/entrypoint.sh" in docker
    assert "libcap2-bin" in docker and "setcap cap_net_raw+ep" in docker
    assert docker.index("ENTRYPOINT") < docker.index('CMD ["labape", "serve"]')


def test_the_entrypoint_is_lf_and_drops_to_the_service_user():
    raw = (CONTAINER / "entrypoint.sh").read_bytes()
    assert b"\r" not in raw
    sh = raw.decode()
    assert sh.startswith("#!/bin/bash")
    for needle in ("setpriv --reuid", "--groups", "/etc/passwd", "/etc/group", ".labape-owner", "chown -R -h", "LABAPE_EXTRA_GIDS"):
        assert needle in sh, needle


def test_the_compose_file_passes_the_ids_to_the_api_and_worker_and_guacd_follows_them():
    compose = text(CONTAINER / "compose.yaml")
    for key in ("LABAPE_UID: ${LABAPE_UID:-}", "LABAPE_GID: ${LABAPE_GID:-}", "LABAPE_EXTRA_GIDS: ${LABAPE_EXTRA_GIDS:-}"):
        assert key in compose
    # the shared environment is merged into both services: a service's own `environment:` would replace it
    worker = compose.split("  labape-worker:")[1].split("\n  caddy:")[0]
    assert "\n    environment:" not in worker
    assert 'user: "${LABAPE_UID:-1000}:${LABAPE_GID:-1000}"' in compose.split("  labape-guacd:")[1].split("\n\n")[0]


def test_setup_and_the_update_agent_write_the_same_keys_once():
    for path in (CONTAINER / "setup.sh", ROOT / "deploy" / "update-agent" / "labape-update.sh"):
        sh = text(path)
        assert "LABAPE_UID=%s" in sh and "LABAPE_GID=%s" in sh and "LABAPE_EXTRA_GIDS=%s" in sh, path
        assert "grep -q '^LABAPE_UID=.'" in sh, path
        assert "getent group kvm libvirt || true" in sh, path           # a missing group must not stop a `set -e` script
    assert "user_ids; (cd" in text(ROOT / "deploy" / "update-agent" / "labape-update.sh")


@pytest.mark.skipif(shutil.which("bash") is None or sys.platform == "win32", reason="needs a POSIX bash (on Windows `bash` is WSL)")
def test_without_a_service_user_the_entrypoint_just_runs_the_command(tmp_path):
    for env in ({}, {"LABAPE_UID": ""}, {"LABAPE_UID": "0"}):
        r = subprocess.run(["bash", str(CONTAINER / "entrypoint.sh"), "echo", "ran"], capture_output=True, text=True,
                           env={"PATH": "/usr/bin:/bin:/mingw64/bin", **env}, cwd=tmp_path)
        assert r.returncode == 0 and r.stdout.strip() == "ran", (env, r.stderr)


def test_the_update_agent_applies_the_acme_lifetime():
    sh = text(ROOT / "deploy" / "update-agent" / "labape-update.sh")
    block = sh.split('if [ "$ACTION" = ca_lifetime ]; then')[1].split('if [ "$ACTION" = authentik_sso ]')[0]
    assert "step ca provisioner update acme --x509-default-dur" in block and 'restart labape-ca' in block
    assert "wait_healthy" in block and "acme_default_hours" in block and "acme_max_hours" in block


def test_the_linked_backups_folder_is_made_the_service_users():
    text = (Path(__file__).resolve().parents[2] / "container" / "entrypoint.sh").read_text(encoding="utf-8")
    assert "/data/backups/linked" in text


def test_every_start_hands_over_the_folders_labape_makes_under_the_data_root():
    """An update recreates the containers, so the entrypoint is where root-era leftovers are caught (design §23.3)."""
    import subprocess
    entry = ROOT / "container" / "entrypoint.sh"
    text = entry.read_text(encoding="utf-8")
    for name in (".downloads", ".uploads", "packer-build", ".labape-files", "templates/*.json", "$root_data/backups", "installers files", "$root_data/isos"):
        assert name in text, name
    assert "-user root" in text and "-not -path '*/.git/*'" in text      # only root's, never the admin's own trees
    compose = (ROOT / "container" / "compose.yaml").read_text(encoding="utf-8")
    assert "LABAPE_DATA_ROOT: ${LABAPE_DATA_ROOT:-/data}" in compose     # the entrypoint needs to know where
    bash = __import__("shutil").which("bash")
    if bash:
        assert subprocess.run([bash, "-n", str(entry)], capture_output=True).returncode == 0
