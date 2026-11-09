import uuid
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.schemas.style import StyleIn, StyleOut


@pytest.fixture(autouse=True)
def default_style_prompt_limit(monkeypatch):
    monkeypatch.delenv("STYLE_PROMPT_MAX_LENGTH", raising=False)
    defaults = Settings(_env_file=None)
    monkeypatch.setattr(
        get_settings(), "style_prompt_max_length", defaults.style_prompt_max_length
    )


@pytest.mark.parametrize("value", ["0", "-1", "invalid", "1.5"])
def test_style_prompt_limit_rejects_invalid_config(monkeypatch, value):
    monkeypatch.setenv("STYLE_PROMPT_MAX_LENGTH", value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_style_prompt_limit_reads_env_file(monkeypatch, tmp_path):
    monkeypatch.delenv("STYLE_PROMPT_MAX_LENGTH", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("STYLE_PROMPT_MAX_LENGTH=50000\n", encoding="utf-8")

    settings = Settings(_env_file=env_file)

    assert settings.style_prompt_max_length == 50000


def test_style_input_accepts_default_limit():
    prompt = "风" * 20000

    assert StyleIn(name="水彩", prompt=prompt).prompt == prompt


def test_style_input_rejects_above_default_limit():
    with pytest.raises(ValidationError, match="prompt"):
        StyleIn(name="水彩", prompt="风" * 20001)


@pytest.mark.parametrize("limit", [1, 3000, 50000])
def test_style_input_uses_configured_prompt_limit(monkeypatch, limit):
    monkeypatch.setattr(get_settings(), "style_prompt_max_length", limit)
    prompt = "风" * limit

    assert StyleIn(name="水彩", prompt=prompt).prompt == prompt
    with pytest.raises(ValidationError, match="prompt"):
        StyleIn(name="水彩", prompt=prompt + "格")


def test_style_input_checks_length_before_trimming(monkeypatch):
    monkeypatch.setattr(get_settings(), "style_prompt_max_length", 3)

    assert StyleIn(name=" 水彩 ", prompt=" 猫 ").model_dump() == {
        "name": "水彩", "prompt": "猫"
    }
    with pytest.raises(ValidationError, match="prompt"):
        StyleIn(name="水彩", prompt=" 猫  ")


@pytest.mark.parametrize("field", ["name", "prompt"])
@pytest.mark.parametrize("value", ["", " \n "])
def test_style_input_rejects_empty_content(field, value):
    payload = {"name": "水彩", "prompt": "胶片质感", field: value}

    with pytest.raises(ValidationError, match=field):
        StyleIn(**payload)


def test_style_input_keeps_name_limit():
    assert StyleIn(name="风" * 64, prompt="水彩").name == "风" * 64
    with pytest.raises(ValidationError, match="name"):
        StyleIn(name="风" * 65, prompt="水彩")


def test_style_output_preserves_existing_prompt_above_new_limit(monkeypatch):
    monkeypatch.setattr(get_settings(), "style_prompt_max_length", 3)
    stored = SimpleNamespace(id=uuid.uuid4(), name="水彩", prompt="风" * 3000)

    result = StyleOut.model_validate(stored)

    assert result.model_dump() == {
        "id": stored.id, "name": "水彩", "prompt": "风" * 3000
    }
