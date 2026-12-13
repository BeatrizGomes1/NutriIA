from threading import Lock
from typing import Any

from google import genai
from google.genai import types

from app.config.settings import Settings, get_settings


client = None
_client_init_lock = Lock()


def _build_client(settings: Settings | None = None):
    settings = settings or get_settings()
    api_key = settings.gemini_api_key
    if not api_key:
        return None

    return genai.Client(api_key=api_key, http_options={"timeout": 20000, "retry_options": {"attempts": 1}})


def generate_response(
    prompt: str,
    *,
    system_instruction: str | None = None,
    model: str | None = None,
    timeout: float | None = None,
    response_mime_type: str | None = None,
) -> str:
    return _generate_content(
        prompt,
        system_instruction=system_instruction,
        model=model,
        timeout=timeout,
        response_mime_type=response_mime_type,
    )


def generate_image_response(prompt: str, image_data: bytes, mime_type: str) -> str:
    if not image_data:
        raise ValueError("Image must not be empty")
    return _generate_content(
        [
            prompt,
            types.Part.from_bytes(data=image_data, mime_type=mime_type),
        ]
    )


def _generate_content(
    contents: str | list[Any],
    *,
    system_instruction: str | None = None,
    model: str | None = None,
    timeout: float | None = None,
    response_mime_type: str | None = None,
) -> str:
    global client

    if not contents or (isinstance(contents, str) and not contents.strip()):
        raise ValueError("Prompt must not be empty")

    settings = get_settings()
    if client is None:
        with _client_init_lock:
            if client is None:
                client = _build_client(settings)

    if client is None:
        raise RuntimeError("GEMINI_API_KEY is not configured")

    if timeout is not None:
        effective_timeout = timeout
    else:
        configured_timeout = getattr(settings, "multiagent_timeout_seconds", None)
        effective_timeout = configured_timeout if configured_timeout is not None else 30.0

    config_kwargs: dict[str, Any] = {
        "http_options": types.HttpOptions(timeout=int(effective_timeout * 1000)),
    }
    if system_instruction is not None:
        config_kwargs["system_instruction"] = system_instruction
    if response_mime_type is not None:
        config_kwargs["response_mime_type"] = response_mime_type

    try:
        response = client.models.generate_content(
            model=model or settings.gemini_model,
            contents=contents,
            config=types.GenerateContentConfig(**config_kwargs),
        )
    except Exception as error:
        raise RuntimeError("Failed to communicate with Gemini") from error

    response_text = getattr(response, "text", None)
    if not response_text:
        raise RuntimeError("Gemini returned an empty response")

    return response_text
