"""Manage this project's website in ~/campus-club-web on the Linux server."""

import argparse
import fcntl
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path.home() / "campus-club-web"
PID_FILE = ROOT / "run.json"
PORT = 18087
# Optional private file with the AI model settings (NAME=VALUE per line, mode 600).
# It lives only on the server, so a restart by the deploy job keeps the key.
LLM_ENV_FILE = ROOT / "llm.env"
LLM_ENV_NAMES = frozenset(
    {
        "LLM_API_KEY",
        "LLM_BASE_URL",
        "LLM_MODEL",
        "LLM_REASONING_EFFORT",
        "LLM_MAX_TOKENS",
        "LLM_TIMEOUT_SECONDS",
        "LLM_STREAM_MAX_SECONDS",
        "LLM_USER_DAILY_LIMIT",
    }
)


def load_llm_env(path=None):
    """Read the allowed LLM_* settings; never raises and never prints a value.

    A missing file means the AI feature stays disabled. A file readable by group or others
    is ignored (the key must not be shared), and unknown names are skipped, so this file
    cannot change DATABASE_URL, TOKEN_SECRET or anything else.
    """
    path = LLM_ENV_FILE if path is None else Path(path)
    try:
        if path.stat().st_mode & 0o077:
            print(f"Ignoring {path.name}: permissions must be 600", flush=True)
            return {}
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError):
        print(f"Ignoring {path.name}: cannot be read", flush=True)
        return {}
    values = {}
    for line in lines:
        name, separator, value = line.strip().partition("=")
        name = name.strip()
        if separator and name in LLM_ENV_NAMES:
            values[name] = value.strip().strip("\"'")
    print("Loaded AI settings: " + (", ".join(sorted(values)) or "none"), flush=True)
    return values


def identity(pid):
    try:
        # Field 22 is the process start time, protecting against PID reuse.
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return None


def running():
    try:
        record = json.loads(PID_FILE.read_text())
        return record if identity(record["pid"]) == record["started"] else None
    except (OSError, ValueError, KeyError):
        return None


def ready():
    try:
        with urlopen(f"http://127.0.0.1:{PORT}/api/test/hello", timeout=2) as response:
            return json.load(response)["data"]["source"] == "server"
    except (OSError, ValueError, KeyError):
        return False


def run():
    os.umask(0o077)
    with (ROOT / "service.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Website supervisor already running") from None
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("0.0.0.0", PORT))
        token_file = ROOT / "token.key"
        try:
            with token_file.open("x") as output:
                output.write(secrets.token_urlsafe(48))
        except FileExistsError:
            pass
        app_config = Path.home() / "campus-club-mysql/etc/app.env"
        database_url = next(
            line.partition("=")[2].strip().strip("\"'")
            for line in app_config.read_text().splitlines()
            if line.startswith("DATABASE_URL=")
        )
        (ROOT / "uploads").mkdir(exist_ok=True)
        env = dict(os.environ)
        env.update(
            DATABASE_URL=database_url,
            TOKEN_SECRET=token_file.read_text().strip(),
            # 上传的图片放在 releases 之外，切换版本后仍可访问
            UPLOAD_DIR=str(ROOT / "uploads"),
        )
        env.update(load_llm_env())  # after the two above; only LLM_* names are accepted
        record = {"pid": os.getpid(), "started": identity(os.getpid()), "port": PORT}
        PID_FILE.write_text(json.dumps(record))
        stopping = False
        child = None

        def shutdown(signum, frame):
            nonlocal stopping
            stopping = True
            if child and child.poll() is None:
                child.terminate()

        signal.signal(signal.SIGTERM, shutdown)
        signal.signal(signal.SIGINT, shutdown)
        try:
            while not stopping:
                release = (ROOT / "current").resolve(strict=True)
                assert release.is_relative_to(ROOT / "releases")
                env["FRONTEND_DIST"] = str(release / "frontend/dist")
                child = subprocess.Popen(
                    [
                        str(release / ".venv/bin/python"),
                        "-m",
                        "uvicorn",
                        "app.website:create_website",
                        "--factory",
                        "--host",
                        "0.0.0.0",
                        "--port",
                        str(PORT),
                        "--workers",
                        "1",
                        "--no-server-header",
                    ],
                    cwd=release / "backend",
                    env=env,
                )
                while child.poll() is None:
                    if stopping:
                        try:
                            child.wait(timeout=15)
                        except subprocess.TimeoutExpired:
                            child.kill()
                        break
                    time.sleep(0.5)
                if not stopping:
                    time.sleep(3)
        finally:
            PID_FILE.unlink(missing_ok=True)


def start():
    if not running():
        ROOT.mkdir(mode=0o700, exist_ok=True)
        with (ROOT / "website.log").open("ab") as log:
            child = subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve()), "run"],
                stdout=log,
                stderr=log,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        for _ in range(60):
            if child.poll() is not None:
                raise SystemExit("Website failed to start; inspect ~/campus-club-web/website.log")
            if running() and ready():
                break
            time.sleep(0.5)
        else:
            stop()
            raise SystemExit("Website startup timed out; supervisor stopped")
    if not ready():
        raise SystemExit("Website process exists but is not ready; inspect website.log")
    print(f"Website ready on server port {PORT}")


def stop():
    record = running()
    if not record:
        print("Website is stopped")
        return
    os.kill(record["pid"], signal.SIGTERM)
    for _ in range(40):
        if not running():
            print("Website stopped; database untouched")
            return
        time.sleep(0.5)
    raise SystemExit("Website has not stopped yet; inspect website.log")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "stop", "restart", "status", "run"])
    action = parser.parse_args().action
    if action == "run":
        run()
    elif action == "status":
        print(json.dumps({"running": bool(running()), "ready": ready(), "port": PORT}))
    elif action == "stop":
        stop()
    else:
        if action == "restart":
            stop()
        start()
