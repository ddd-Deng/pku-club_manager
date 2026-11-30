"""Linux course server: install successful main builds from GitHub Releases."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path
from urllib.request import Request, urlopen

REPOSITORY = "ddd-Deng/pku-club_manager"
API = f"https://api.github.com/repos/{REPOSITORY}"
ROOT = Path.home() / "campus-club-web"
CURRENT = ROOT / "current"
RELEASES = ROOT / "releases"
PENDING = ROOT / "migration-in-progress"
SITE = "http://127.0.0.1:18087"


def fetch_json(url):
    request = Request(url, headers={"User-Agent": "campus-club-deploy"})
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def main_commit():
    sha = fetch_json(f"{API}/git/ref/heads/main")["object"]["sha"]
    if not re.fullmatch("[a-f0-9]{40}", sha):
        raise ValueError("Invalid main commit")
    return sha


def release_asset(sha):
    runs = fetch_json(
        f"{API}/actions/workflows/website.yml/runs?branch=main&head_sha={sha}&per_page=1"
    )["workflow_runs"]
    if not runs:
        return None
    run = runs[0]
    if not (
        run["conclusion"] == "success"
        and run["head_sha"] == sha
        and run["head_branch"] == "main"
        and run["head_repository"]["full_name"].lower() == REPOSITORY.lower()
        and run["event"] in {"push", "workflow_dispatch"}
    ):
        return None
    tag = f"website-{int(run['id'])}-{int(run['run_attempt'])}"
    release = fetch_json(f"{API}/releases/tags/{tag}")
    if release["target_commitish"] != sha or release["author"]["login"] != "github-actions[bot]":
        raise ValueError("Release does not match the tested commit and publisher")
    (asset,) = [a for a in release["assets"] if a["name"] == "website.tar.gz"]
    return asset


def unpack(asset, directory, sha):
    digest = asset["digest"]
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise ValueError("Missing release checksum")
    with tempfile.TemporaryFile(dir=directory) as archive:
        with urlopen(asset["browser_download_url"], timeout=90) as response:
            shutil.copyfileobj(response, archive)
        archive.seek(0)
        if hashlib.file_digest(archive, "sha256").hexdigest() != digest[7:]:
            raise ValueError("Release checksum mismatch")
        archive.seek(0)
        with tarfile.open(fileobj=archive, mode="r:gz") as bundle:
            for member in bundle.getmembers():
                path = Path(member.name)
                if (
                    not path.parts
                    or path.parts[0] not in {"backend", "frontend", "wheels"}
                    or ".." in path.parts
                    or not (member.isdir() or member.isfile())
                ):
                    raise ValueError("Unexpected release archive entry")
            bundle.extractall(directory, filter="data")
    if installed_commit(directory) != sha:
        raise ValueError("Incorrect commit inside release")


def installed_commit(directory):
    marker = directory / "frontend/dist/version.json"
    return json.loads(marker.read_text())["commit"] if marker.is_file() else None


def database_env(filename):
    config = Path.home() / "campus-club-mysql/etc" / filename
    url = next(
        line.partition("=")[2].strip().strip("\"'")
        for line in config.read_text().splitlines()
        if line.startswith("DATABASE_URL=")
    )
    return {**os.environ, "DATABASE_URL": url}


def migrate(directory, python):
    # Get the actual revisions using only the normal application credential.
    inspect = """
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from app.config import Settings
from sqlalchemy import create_engine
cfg = ScriptDirectory.from_config(Config('alembic.ini'))
with create_engine(Settings().database_url).connect() as connection:
    current = MigrationContext.configure(connection).get_current_heads()
if set(current) == set(cfg.get_heads()):
    print('current')
else:
    if len(current) != 1 or len(cfg.get_heads()) != 1:
        raise RuntimeError('Unexpected migration history')
    list(cfg.iterate_revisions(cfg.get_current_head(), current[0]))
    print('upgrade')
"""
    backend = directory / "backend"
    options = {"cwd": backend, "env": database_env("app.env")}
    result = subprocess.check_output([python, "-c", inspect], text=True, **options).strip()
    if result == "current":
        return
    if result != "upgrade":
        raise ValueError("Unknown database state")
    subprocess.run(
        [sys.executable, Path.home() / "campus-club-shared-mysql.py", "backup"],
        check=True,
        timeout=600,
    )
    PENDING.write_text(str(directory) + "\n")
    subprocess.run(
        [python, "-m", "alembic", "upgrade", "head"],
        cwd=backend,
        env=database_env("migration.env"),
        check=True,
        timeout=600,
    )
    if subprocess.check_output([python, "-c", inspect], text=True, **options).strip() != "current":
        raise RuntimeError("Database did not reach the required revision")
    PENDING.unlink()


def switch(directory):
    link = ROOT / "current.next"
    link.unlink(missing_ok=True)
    link.symlink_to(directory, target_is_directory=True)
    link.replace(CURRENT)
    subprocess.run([sys.executable, ROOT / "server_web.py", "restart"], timeout=120, check=True)


def check_site(sha):
    if fetch_json(f"{SITE}/version.json")["commit"] != sha:
        raise RuntimeError("Website serves an unexpected release")
    if fetch_json(f"{SITE}/api/clubs?pageSize=1")["code"] != 0:
        raise RuntimeError("Website database check failed")
    with urlopen(SITE + "/", timeout=10) as response:
        if response.headers.get_content_type() != "text/html":
            raise RuntimeError("Frontend check failed")


def deploy():
    if PENDING.exists():
        raise RuntimeError("Inspect the previous migration before clearing migration-in-progress")
    sha = main_commit()
    previous = CURRENT.resolve(strict=True)
    if installed_commit(previous) == sha:
        return
    asset = release_asset(sha)
    if not asset:
        return
    directory = Path(tempfile.mkdtemp(dir=RELEASES, prefix=f"ci-{sha[:12]}-"))
    try:
        unpack(asset, directory, sha)
        python = directory / ".venv/bin/python"
        subprocess.run([sys.executable, "-m", "venv", directory / ".venv"], check=True)
        wheels = directory / "wheels"
        subprocess.run(
            [
                python,
                "-m",
                "pip",
                "install",
                "--no-index",
                "--find-links",
                wheels,
                "campus-club-backend",
            ],
            check=True,
            timeout=240,
        )
        subprocess.run([python, "-m", "pip", "check"], check=True)
        shutil.rmtree(wheels)
        if main_commit() != sha:
            print("Superseded before activation", sha, flush=True)
            return
        migrate(directory, python)
        try:
            switch(directory)
            check_site(sha)
        except BaseException:
            print("Activation failed; switching application back to", previous.name, flush=True)
            switch(previous)
            raise
        print("Deployed", sha, flush=True)
        for item in RELEASES.glob("ci-*"):
            if item.is_dir() and not item.is_symlink() and item not in {previous, directory}:
                shutil.rmtree(item)
    finally:
        if CURRENT.resolve() != directory and not PENDING.exists():
            shutil.rmtree(directory, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    options = parser.parse_args()
    os.umask(0o077)
    with (ROOT / "deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            try:
                deploy()
            except Exception as error:
                # Avoid including credentials in database or subprocess diagnostics.
                print(f"Deploy check failed: {type(error).__name__}: {error}", flush=True)
                if options.once:
                    raise
            if options.once:
                return
            time.sleep(180)


if __name__ == "__main__":
    main()
