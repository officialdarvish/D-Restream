"""Integration tests for the management CLI without touching host services."""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as working:
    root = Path(working)
    repo = root / "repo"
    scripts = repo / "scripts"
    scripts.mkdir(parents=True)
    lib = root / "lib"
    bin_dir = root / "bin"
    bin_dir.mkdir()
    etc = root / "etc"
    etc.mkdir()
    log = root / "log"
    stub = root / "stub"
    stub.mkdir()
    for name in ("git", "docker", "systemctl"):
        f = stub / name
        f.write_text('#!/bin/bash\nset -eu\nprintf "%s\\n" "${0##*/} $*" >>"$LOG"\n[[ ${0##*/} != git || ${FAIL_PULL:-0} == 0 ]]\n')
        f.chmod(0o755)
    for name in ("update", "node-status"):
        (scripts / (name + ".sh")).write_text(f'printf "%s\\n" "{name} $*" >>"$LOG"\n')
    (scripts / "domains.py").write_text(
        'import sys; print("DOMAINS", " ".join(sys.argv[1:]))\n')
    env = dict(os.environ, PATH=f"{stub}:{os.environ['PATH']}", LOG=str(log))
    installer = (ROOT / "scripts/install-cli.sh").read_text()
    installer = installer.replace("/usr/local/lib/d-restream-cli", str(lib))
    installer = installer.replace("/usr/local/bin", str(bin_dir))
    (scripts / "install-cli.sh").write_text(installer)
    cli = (ROOT / "scripts/cli.sh").read_text()
    cli = cli.replace('[[ $EUID -eq 0 ]]', 'true').replace('cd /opt/d-restream\n', f'cd "{repo}"\n')
    cli = cli.replace('/etc/d-restream/role', str(etc / "role"))
    (scripts / "cli.sh").write_text(cli)

    def call(*args, expected=0, input=None, fail=False):
        result = subprocess.run(args, env=dict(env, FAIL_PULL=str(int(fail))), text=True,
                                capture_output=True, input=input, timeout=5)
        assert result.returncode == expected, (args, result)
        return result.stdout + result.stderr

    def link(name):
        return str(bin_dir / name)

    install = ("bash", str(scripts / "install-cli.sh"))
    legacy = bin_dir / "d"
    legacy.write_text("# D RESTREAM QUICK UPDATE for /opt/d-restream\n")
    call(*install)
    assert legacy.is_symlink() and (lib / "legacy-d").is_file()
    call(*install)
    assert "Usage: sg" in call(link("sg"), "--help")
    assert "SERVICE GAMING CENTER" in call(link("sg"), input="0\n")
    assert "DOMAINS master list" in call(link("sg"), "domains", "list")
    assert "DOMAINS master" in call(link("sg"), input="4\n0\n")
    call(link("sg"), "nonsense", expected=1)
    call(link("sg"), "update", "extra", expected=1)
    call(link("sg"), "update", fail=True, expected=1)
    assert log.read_text().splitlines() == ["git pull --ff-only origin main"]
    log.write_text("")
    call(link("d"), "restream", "update")
    call(link("sg"), "update")
    assert log.read_text().splitlines() == ["git pull --ff-only origin main", "update "] * 2
    call(link("sg"), "status")
    call(link("sg"), "enroll")
    assert "docker compose -p d-restream ps" in log.read_text()
    assert "docker compose -p d-restream exec -T panel" in log.read_text()
    (etc / "role").write_text("node\n")
    assert "DOMAINS node dns example.com" in call(link("sg"), "domains", "dns", "example.com")
    assert "DOMAINS node" in call(link("sg"), input="7\n0\n")
    call(link("sg"), "status")
    assert "systemctl --no-pager is-active d-restream-worker.service" in log.read_text()
    assert "node-status status" in log.read_text()
    assert "Generate enrollment codes on the master." in call(link("sg"), "enroll", expected=1)
    (etc / "role").write_text("arbitrary\n")
    assert "Invalid Service Gaming role" in call(link("sg"), "update", expected=1)
    (etc / "role").unlink()
    for name in ("sg", "d"):
        f = bin_dir / name
        f.unlink()
        f.write_text("unrelated\n")
    assert "Existing" in call(*install)
    for name in ("sg", "d"):
        assert (bin_dir / name).read_text() == "unrelated\n"
    call(link("sg-service-gaming"), "status")
    call(link("d-restream"), "restream", "status")
    old_backup = (lib / "legacy-d").read_text()
    assert "D RESTREAM QUICK UPDATE" in old_backup
    (bin_dir / "d-restream").unlink()
    (bin_dir / "d-restream").symlink_to("/absent/unrelated")
    call(*install)
    assert os.readlink(bin_dir / "d-restream") == "/absent/unrelated"
print("CLI integration checks passed")
