from pathlib import Path

import pytest
from pydantic import ValidationError

from config import InstanceSettings


def test_optional_openai_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GATEWAY_URL", "ws://test")
    monkeypatch.setenv("KIRIBOT_INSTANCE_TOKEN", "test")

    settings = InstanceSettings()  # pyright: ignore[reportCallIssue]
    assert settings.openai_model is None
    assert str(settings.openai_base_url) == "https://api.openai.com/v1"

    monkeypatch.setenv("OPENAI_BASE_URL", "https://example.org/v1")
    with pytest.raises(ValidationError, match="OPENAI_API_KEY"):
        InstanceSettings()  # pyright: ignore[reportCallIssue]
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    settings = InstanceSettings()  # pyright: ignore[reportCallIssue]
    assert str(settings.openai_base_url) == "https://example.org/v1"
    assert (
        settings.openai_api_key
        and settings.openai_api_key.get_secret_value() == "test-key"
    )
    assert settings.openai_model == "test-model"

    monkeypatch.setenv("PORT", "8001")
    assert InstanceSettings().port == 8001  # pyright: ignore[reportCallIssue]


def test_instance_ignores_dotenv(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "GATEWAY_URL=ws://from-dotenv\nKIRIBOT_INSTANCE_TOKEN=from-dotenv\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GATEWAY_URL", "ws://from-manager")
    monkeypatch.setenv("KIRIBOT_INSTANCE_TOKEN", "from-manager")

    settings = InstanceSettings()  # pyright: ignore[reportCallIssue]

    assert settings.gateway_url == "ws://from-manager"
    assert settings.kiribot_instance_token == "from-manager"


def test_instance_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GATEWAY_URL", "ws://test")
    monkeypatch.setenv("KIRIBOT_INSTANCE_TOKEN", "test")
    monkeypatch.delenv("DATA_DIR", raising=False)
    assert InstanceSettings().data_dir == Path(__file__).resolve().parents[1] / "data"  # pyright: ignore[reportCallIssue]
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    directory = InstanceSettings().data_dir  # pyright: ignore[reportCallIssue]
    assert directory == tmp_path
