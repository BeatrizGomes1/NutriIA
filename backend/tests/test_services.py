from types import SimpleNamespace

import pytest

from app.config.settings import Settings
from app.gemini import client as gemini_client


def test_default_settings_use_available_gemini_model(monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    assert Settings(_env_file=None).gemini_model == "gemini-3.6-flash"


def test_generate_response_uses_model_and_content(monkeypatch):
    class FakeResponse:
        text = "Resposta simulada"

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            assert model == "gemini-3.6-flash"
            assert contents == "prompt de teste"
            assert config is not None
            return FakeResponse()

    class FakeClient:
        models = FakeModels()

    monkeypatch.setattr(gemini_client, "client", FakeClient())
    monkeypatch.setattr(
        gemini_client,
        "get_settings",
        lambda: SimpleNamespace(gemini_api_key=None, gemini_model="gemini-3.6-flash"),
    )

    assert gemini_client.generate_response("prompt de teste") == "Resposta simulada"


def test_generate_response_without_client_raises_configuration_error(monkeypatch):
    monkeypatch.setattr(gemini_client, "client", None)
    monkeypatch.setattr(
        gemini_client,
        "get_settings",
        lambda: SimpleNamespace(gemini_api_key=None, gemini_model="gemini-3.6-flash"),
    )

    with pytest.raises(RuntimeError, match="GEMINI_API_KEY is not configured"):
        gemini_client.generate_response("qualquer prompt")


def test_generate_response_rejects_empty_prompt():
    with pytest.raises(ValueError, match="Prompt must not be empty"):
        gemini_client.generate_response("  ")


def test_generate_response_rejects_empty_response(monkeypatch):
    class FakeResponse:
        text = ""

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            return FakeResponse()

    class FakeClient:
        models = FakeModels()

    monkeypatch.setattr(gemini_client, "client", FakeClient())
    monkeypatch.setattr(
        gemini_client,
        "get_settings",
        lambda: SimpleNamespace(gemini_api_key=None, gemini_model="gemini-3.6-flash"),
    )

    with pytest.raises(RuntimeError, match="Gemini returned an empty response"):
        gemini_client.generate_response("prompt de teste")


def test_generate_image_response_builds_multimodal_image_input(monkeypatch):
    captured = {}

    class FakeResponse:
        text = "JSON do rótulo"

    class FakeModels:
        def generate_content(self, *, model, contents, config):
            captured["model"] = model
            captured["contents"] = contents
            return FakeResponse()

    class FakeClient:
        models = FakeModels()

    monkeypatch.setattr(gemini_client, "client", FakeClient())
    monkeypatch.setattr(
        gemini_client,
        "get_settings",
        lambda: SimpleNamespace(gemini_api_key=None, gemini_model="gemini-3.6-flash"),
    )

    result = gemini_client.generate_image_response("leia o rótulo", b"image-bytes", "image/png")

    assert result == "JSON do rótulo"
    assert captured["model"] == "gemini-3.6-flash"
    assert captured["contents"][0] == "leia o rótulo"
    assert captured["contents"][1].inline_data.data == b"image-bytes"
    assert captured["contents"][1].inline_data.mime_type == "image/png"


def test_generate_response_wraps_api_errors(monkeypatch):
    class FakeModels:
        def generate_content(self, *, model, contents, config):
            raise OSError("network unavailable")

    class FakeClient:
        models = FakeModels()

    monkeypatch.setattr(gemini_client, "client", FakeClient())
    monkeypatch.setattr(
        gemini_client,
        "get_settings",
        lambda: SimpleNamespace(gemini_api_key=None, gemini_model="gemini-3.6-flash"),
    )

    with pytest.raises(RuntimeError, match="Failed to communicate with Gemini") as error:
        gemini_client.generate_response("prompt de teste")

    assert isinstance(error.value.__cause__, OSError)
