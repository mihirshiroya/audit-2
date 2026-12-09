"""The only module that talks to Gemini. Everything else sees `generate()` and `ProviderError`."""

from django.conf import settings

from .models import AIStatus


class ProviderError(Exception):
    def __init__(self, status: str, message: str):
        super().__init__(message)
        self.status = status


class GeminiProvider:
    def __init__(self, api_key: str, model: str, timeout_seconds: int):
        from google import genai
        from google.genai import types

        self.model = model
        self._types = types
        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=timeout_seconds * 1000))

    def generate(self, prompt: str, schema: dict) -> str:
        from google.genai import errors

        try:
            response = self._client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=self._types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_json_schema=schema,
                    temperature=0,
                ),
            )
        except errors.ClientError as error:
            status = AIStatus.QUOTA_EXCEEDED if error.code == 429 else AIStatus.UNAVAILABLE
            raise ProviderError(status, f"Gemini {error.code}: {error.message}") from None
        except errors.APIError as error:
            raise ProviderError(AIStatus.UNAVAILABLE, f"Gemini {error.code}: {error.message}") from None
        except (TimeoutError, OSError) as error:
            raise ProviderError(AIStatus.UNAVAILABLE, f"Gemini request failed: {error}") from None
        return response.text or ""


def ai_enabled() -> bool:
    return bool(settings.GEMINI_API_KEY)


def get_provider() -> GeminiProvider | None:
    """None means AI is disabled. The key never leaves the backend."""
    if not ai_enabled():
        return None
    return GeminiProvider(settings.GEMINI_API_KEY, settings.GEMINI_MODEL, settings.GEMINI_TIMEOUT_SECONDS)
