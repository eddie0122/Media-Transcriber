"""Tests for the translation-related settings."""

from __future__ import annotations

from app.config import load_settings


def test_translation_defaults():
    settings = load_settings({})
    assert settings.translation_base_url == "http://host.docker.internal:1234/v1"
    assert settings.translation_model is None
    assert settings.translation_api_key is None
    assert settings.translation_batch_size == 25
    assert settings.translation_timeout_s == 300.0
    assert settings.translation_configured is False


def test_translation_env_is_read():
    settings = load_settings(
        {
            "TRANSLATION_BASE_URL": "http://localhost:1234/v1/",
            "TRANSLATION_MODEL": "gemma-4-e4b",
            "TRANSLATION_API_KEY": "sk-test",
            "TRANSLATION_BATCH_SIZE": "10",
            "TRANSLATION_TIMEOUT_S": "12.5",
        }
    )
    assert settings.translation_base_url == "http://localhost:1234/v1"
    assert settings.translation_model == "gemma-4-e4b"
    assert settings.translation_api_key == "sk-test"
    assert settings.translation_batch_size == 10
    assert settings.translation_timeout_s == 12.5
    assert settings.translation_configured is True


def test_blank_model_and_key_disable_translation():
    settings = load_settings(
        {"TRANSLATION_MODEL": "   ", "TRANSLATION_API_KEY": "  "}
    )
    assert settings.translation_model is None
    assert settings.translation_api_key is None
    assert settings.translation_configured is False


def test_translation_batch_size_is_clamped_to_one():
    assert load_settings({"TRANSLATION_BATCH_SIZE": "0"}).translation_batch_size == 1
    assert (
        load_settings({"TRANSLATION_BATCH_SIZE": "-4"}).translation_batch_size
        == 1
    )
