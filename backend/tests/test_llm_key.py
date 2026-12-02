import asyncio

import pytest


def test_save_env_keeps_other_lines(tmp_path, monkeypatch):
    from app import config

    env = tmp_path / ".env"
    env.write_text("# comment\nSB_OCR=false\nSB_XAI_API_KEY=old\n", encoding="utf-8")
    monkeypatch.setattr(config, "ENV_FILE", env)
    monkeypatch.setattr(config.settings, "xai_api_key", "")
    monkeypatch.setattr(config.settings, "xai_model", "")
    config.save_env({"xai_api_key": "xai-new", "xai_model": "grok-x"})
    assert env.read_text(encoding="utf-8") == "# comment\nSB_OCR=false\nSB_XAI_API_KEY=xai-new\nSB_XAI_MODEL=grok-x\n"
    assert config.settings.xai_api_key == "xai-new"


def test_unknown_key_format_is_rejected():
    from app import ask

    with pytest.raises(ValueError, match="doesn't look like"):
        asyncio.run(ask.connect_key("sk-something"))


def test_picks_fast_text_model():
    from app.ask import _pick_xai_model

    ids = ["grok-imagine-image", "grok-4", "grok-4-fast-reasoning", "grok-4-fast-non-reasoning", "grok-embed"]
    assert _pick_xai_model(ids) == "grok-4-fast-non-reasoning"
