"""AI 配置项与测试联网护栏。"""

import socket

import pytest

from app.config import BACKEND_DIR, Settings


def test_ai_is_disabled_by_default_and_nothing_is_hardcoded():
    settings = Settings(_env_file=None)
    assert settings.llm_api_key.get_secret_value() == ""
    assert (settings.llm_base_url, settings.llm_model, settings.llm_reasoning_effort) == (
        "",
        "",
        "",
    )
    assert (settings.llm_max_tokens, settings.llm_timeout_seconds, settings.kb_min_score) == (
        2048,
        60,
        0,
    )


def test_api_key_is_not_shown_in_repr():
    settings = Settings(_env_file=None, llm_api_key="fake-key-for-test")
    assert "fake-key-for-test" not in repr(settings)


def test_env_example_lists_every_ai_setting_without_a_key():
    lines = (BACKEND_DIR / ".env.example").read_text(encoding="utf-8").splitlines()
    values = dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))
    for name in Settings.model_fields:
        if name.startswith(("llm_", "kb_")):
            assert name.upper() in values
    assert values["LLM_API_KEY"] == ""


def test_outbound_connections_are_blocked():
    with socket.socket() as probe, pytest.raises(RuntimeError, match="禁止联网"):
        probe.connect(("192.0.2.1", 443))
