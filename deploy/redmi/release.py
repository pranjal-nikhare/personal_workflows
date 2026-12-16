"""Run under Termux runit. Only promote the tested upstream main tip."""
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess as sp
import sys
import time
import urllib.request

ROOT = Path.home() / "server/mi"
os.chdir(ROOT)
REPO = "pranjal-nikhare/personal_workflows"
URL = f"https://api.github.com/repos/{REPO}/actions/workflows/redmi.yml/runs"
SERVICE = os.environ["PREFIX"] + "/var/service/mi-api"
CURRENT = Path("current")
RELEASES = Path("releases")
RELEASES.mkdir(exist_ok=True)


def output(*args):
    return sp.check_output(args, text=True, timeout=60).strip()


def git(*args):
    return output("git", "-C", "source", *args)


def tip():
    return git("ls-remote", "origin", "refs/heads/main").split()[0]


def healthy():
    for _ in range(25):
        try:
            data = json.loads(output(str(Path.home() / "bin/mi-attendance"), "status"))
            with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=3) as response:
                health = json.load(response)
            if data and health["storage_mode"] == "postgres" and health["db_connected"]:
                return True
        except (OSError, ValueError, KeyError, sp.SubprocessError):
            pass
        time.sleep(1)
    return False


def switch(target):
    # PRoot does not reliably relay TERM to Uvicorn. Stop its own child too.
    status = output("sv", "status", SERVICE)
    pid = re.search(r"^run: .*?\(pid (\d+)\)", status)
    sp.run(["sv", "-w", "1", "down", SERVICE], check=False)
    if pid:
        for row in output("ps", "-eo", "pid,ppid,comm").splitlines():
            fields = row.split()
            if len(fields) >= 3 and fields[1] == pid[1] and fields[2].endswith("python3"):
                try:
                    os.kill(int(fields[0]), signal.SIGTERM)
                except ProcessLookupError:
                    pass
    try:
        output("sv", "-w", "20", "down", SERVICE)
        link = Path("current.new")
        link.unlink(missing_ok=True)
        link.symlink_to(target)
        link.replace(CURRENT)
    finally:
        output("sv", "up", SERVICE)
    if not healthy():
        raise RuntimeError("API readiness check failed")


def deploy():
    sha = tip()
    if not re.fullmatch("[a-f0-9]{40}", sha):
        raise ValueError("Invalid Git revision")
    dest = RELEASES / sha
    if CURRENT.resolve() == dest.resolve():
        return
    query = f"?event=push&branch=main&head_sha={sha}&per_page=1"
    with urllib.request.urlopen(URL + query, timeout=25) as response:
        runs = json.load(response)["workflow_runs"]
    if not runs or runs[0]["conclusion"] != "success" or runs[0]["head_sha"] != sha:
        print("Waiting for successful main CI", sha, flush=True)
        return
    marker = RELEASES / "rejected"
    if marker.exists() and marker.read_text() == str(runs[0]["run_started_at"]):
        return
    git("fetch", "--depth=1", "origin", "main")
    if git("rev-parse", "FETCH_HEAD") != sha:
        return
    stage = RELEASES / (sha + ".stage")
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir()
    with sp.Popen(["git", "-C", "source", "archive", sha, "backend", "workflows",
                   "deploy/redmi/serve.py", "pyproject.toml"], stdout=sp.PIPE) as proc:
        sp.run(["tar", "-xf", "-", "-C", stage], stdin=proc.stdout, check=True)
        if proc.wait():
            raise RuntimeError("Archive failed")
    shutil.copy(stage / "deploy/redmi/serve.py", stage / "serve.py")
    sp.run(["./linux", "/usr/bin/env", "PYTHONHOME=/opt/python/usr",
            "LD_LIBRARY_PATH=/opt/python/usr/lib", "PYTHONPATH=/opt/mi",
            "/opt/python/usr/bin/python3", "-m", "unittest", "discover",
            "-s", "workflows/attendance/tests"], env=dict(os.environ, MI_RELEASE=str(stage.resolve())),
           check=True, timeout=120)
    if tip() != sha:
        return
    if dest.exists():
        shutil.rmtree(dest)
    stage.rename(dest)
    old = CURRENT.readlink() if CURRENT.is_symlink() else Path(".")
    Path("previous-release").write_text(str(old))
    try:
        switch(dest)
    except Exception:
        marker.write_text(str(runs[0]["run_started_at"]))
        print("Rolling back", sha, flush=True)
        switch(old)
        raise
    print("Deployed", sha, flush=True)
    for item in RELEASES.iterdir():
        if re.fullmatch("[a-f0-9]{40}", item.name) and item not in (dest, old):
            shutil.rmtree(item)


if __name__ == "__main__":
    lock = open("release.lock", "a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    while True:
        try:
            deploy()
        except Exception as exc:
            print(time.ctime(), repr(exc), file=sys.stderr, flush=True)
            if "--once" in sys.argv:
                raise
        if "--once" in sys.argv:
            break
        time.sleep(180)
