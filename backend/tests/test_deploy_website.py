"""Exercise the Linux deployment worker with temporary release directories and no server."""

import importlib.util
from pathlib import Path
from unittest.mock import Mock

import pytest

pytest.importorskip("fcntl")
script = Path(__file__).resolve().parents[2] / "scripts/deploy_website.py"
spec = importlib.util.spec_from_file_location("deploy_website", script)
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


@pytest.fixture
def site(tmp_path, monkeypatch):
    releases = tmp_path / "releases"
    previous = releases / "original"
    previous.mkdir(parents=True)
    current = tmp_path / "current"
    current.symlink_to(previous)
    for key, value in {
        "ROOT": tmp_path,
        "CURRENT": current,
        "RELEASES": releases,
        "PENDING": tmp_path / "pending",
    }.items():
        monkeypatch.setattr(worker, key, value)
    monkeypatch.setattr(worker, "main_commit", lambda: "f" * 40)
    return previous


def test_failed_ci_does_not_touch_live_release(site, monkeypatch):
    monkeypatch.setattr(
        worker,
        "fetch_json",
        lambda _: {
            "workflow_runs": [
                {
                    "conclusion": "failure",
                }
            ]
        },
    )
    monkeypatch.setattr(worker.subprocess, "run", Mock(side_effect=AssertionError))
    worker.deploy()
    assert worker.CURRENT.resolve() == site
    assert list(worker.RELEASES.iterdir()) == [site]


def test_failed_health_check_switches_back(site, monkeypatch):
    monkeypatch.setattr(worker, "release_asset", lambda _: True)
    monkeypatch.setattr(worker, "unpack", lambda _, dest, sha: (dest / "wheels").mkdir())
    monkeypatch.setattr(worker.subprocess, "run", Mock())
    monkeypatch.setattr(worker, "migrate", Mock())
    monkeypatch.setattr(worker, "check_site", Mock(side_effect=RuntimeError("unhealthy")))
    with pytest.raises(RuntimeError, match="unhealthy"):
        worker.deploy()
    assert worker.CURRENT.resolve() == site
    assert list(worker.RELEASES.iterdir()) == [site]
