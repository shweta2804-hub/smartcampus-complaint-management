"""Settings are environment-driven and honour documented defaults."""

import pytest
from pydantic_settings import BaseSettings

from app.core.config import Settings


@pytest.fixture(autouse=True)
def _isolate_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make settings tests deterministic regardless of the host/container env."""
    for key in (
        "APP_ENV",
        "API_V1_PREFIX",
        "DATABASE_URL",
        "REDIS_URL",
        "QUEUE_PROVIDER",
        "STORAGE_PROVIDER",
        "STORAGE_BUCKET",
        "EMAIL_PROVIDER",
        "CORS_ORIGINS",
    ):
        monkeypatch.delenv(key, raising=False)


def test_defaults_match_the_documented_configuration() -> None:
    settings = Settings(_env_file=None)
    assert settings.app_env == "development"
    assert settings.api_v1_prefix == "/api/v1"
    assert settings.queue_provider == "redis"
    assert settings.storage_provider == "local"
    assert settings.email_provider == "console"
    # Phase 6 storage defaults (environment-driven, dev-safe).
    assert settings.storage_dir == "uploads"
    assert settings.upload_max_size_bytes == 10 * 1024 * 1024
    assert settings.storage_endpoint_url == ""
    assert settings.storage_access_key == ""
    assert settings.storage_secret_key == ""


def test_cors_origins_are_parsed_from_comma_separated_string() -> None:
    settings = Settings(_env_file=None, cors_origins="http://localhost:5173, http://localhost:8000")
    assert settings.cors_origins_list == [
        "http://localhost:5173",
        "http://localhost:8000",
    ]


def test_environment_variables_override_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUEUE_PROVIDER", "sqs")
    monkeypatch.setenv("STORAGE_PROVIDER", "s3")
    settings = Settings(_env_file=None)
    assert settings.queue_provider == "sqs"
    assert settings.storage_provider == "s3"


def test_settings_is_a_pydantic_base_model() -> None:
    assert isinstance(Settings(_env_file=None), BaseSettings)