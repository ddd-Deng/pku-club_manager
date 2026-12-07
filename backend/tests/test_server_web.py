"""server_web.py 读取服务器上的私有模型配置文件：只在临时目录里测，不涉及服务器。"""

import importlib.util
import os
from pathlib import Path

import pytest

pytest.importorskip("fcntl")
script = Path(__file__).resolve().parents[2] / "scripts/server_web.py"
spec = importlib.util.spec_from_file_location("server_web", script)
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

SECRET = "fake-key-for-test-0000"


def write(tmp_path, text, mode=0o600):
    path = tmp_path / "llm.env"
    path.write_text(text, encoding="utf-8")
    os.chmod(path, mode)
    return path


def test_reads_the_allowed_names_and_strips_quotes_and_comments(tmp_path, capsys):
    path = write(
        tmp_path,
        "# 注释\n\nLLM_API_KEY=" + SECRET + "\nLLM_BASE_URL = 'https://llm.invalid/v1'\n"
        'LLM_MODEL="fake-model"\nLLM_REASONING_EFFORT=low\n'
        "LLM_USER_DAILY_LIMIT=20\nnot a setting\n",
    )
    assert server.load_llm_env(path) == {
        "LLM_API_KEY": SECRET,
        "LLM_BASE_URL": "https://llm.invalid/v1",
        "LLM_MODEL": "fake-model",
        "LLM_REASONING_EFFORT": "low",
        "LLM_USER_DAILY_LIMIT": "20",
    }
    assert SECRET not in capsys.readouterr().out  # 输出里只有名字，没有值


def test_other_names_cannot_be_set_from_the_file(tmp_path):
    path = write(
        tmp_path,
        "DATABASE_URL=mysql://evil\nTOKEN_SECRET=x\nPATH=/tmp\nLLM_API_KEY=" + SECRET + "\n",
    )
    assert server.load_llm_env(path) == {"LLM_API_KEY": SECRET}


@pytest.mark.parametrize("mode", [0o640, 0o644, 0o604, 0o660])
def test_a_file_others_can_read_is_ignored(tmp_path, mode, capsys):
    path = write(tmp_path, "LLM_API_KEY=" + SECRET + "\n", mode)
    assert server.load_llm_env(path) == {}
    output = capsys.readouterr().out
    assert "permissions must be 600" in output and SECRET not in output


def test_missing_or_unreadable_file_means_ai_stays_disabled(tmp_path, capsys):
    assert server.load_llm_env(tmp_path / "absent.env") == {}
    bad = tmp_path / "bad.env"
    bad.write_bytes(b"\xff\xfe\x00LLM_API_KEY=" + SECRET.encode())
    os.chmod(bad, 0o600)
    assert server.load_llm_env(bad) == {}
    assert SECRET not in capsys.readouterr().out


def test_empty_file_loads_nothing(tmp_path):
    assert server.load_llm_env(write(tmp_path, "")) == {}


def test_default_path_is_next_to_the_other_server_files():
    assert server.LLM_ENV_FILE == server.ROOT / "llm.env"
    assert "DATABASE_URL" not in server.LLM_ENV_NAMES
    assert all(name.startswith("LLM_") for name in server.LLM_ENV_NAMES)


def test_supervisor_applies_the_file_after_the_database_settings():
    text = script.read_text(encoding="utf-8")
    assert text.index("TOKEN_SECRET=token_file.read_text()") < text.index(
        "env.update(load_llm_env())"
    )
