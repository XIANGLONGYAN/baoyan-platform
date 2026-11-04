"""OrcaRouter provider — OpenAI-compatible LLM backend.

Optional, non-exclusive. Default stack remains DeepSeek.
Get a key at https://orcarouter.ai — never commit it.

Env:
  ORCAROUTER_API_KEY     required when this provider is selected
  ORCAROUTER_BASE_URL    default https://api.orcarouter.ai/v1
  LLM_MODEL              default orcarouter/auto
"""

import os

PROVIDER_ID = "orcarouter"
PROVIDER_NAME = "OrcaRouter"
ORCAROUTER_BASE_URL = "https://api.orcarouter.ai/v1"
ORCAROUTER_DEFAULT_MODEL = "orcarouter/auto"
ORCAROUTER_API_KEY_ENV = "ORCAROUTER_API_KEY"
ORCAROUTER_APP_URL = "https://github.com/zzhisyyds2/teacher-analysis"
ORCAROUTER_APP_NAME = "teacher-analysis"


class OrcaRouterProvider:
    """Thin OpenAI-compatible client config for OrcaRouter."""

    id = PROVIDER_ID
    name = PROVIDER_NAME
    base_url = os.environ.get("ORCAROUTER_BASE_URL", ORCAROUTER_BASE_URL)
    model = os.environ.get("LLM_MODEL", ORCAROUTER_DEFAULT_MODEL)

    @staticmethod
    def api_key() -> str:
        return os.environ.get(ORCAROUTER_API_KEY_ENV, "") or os.environ.get(
            "OPENAI_API_KEY", ""
        )

    @classmethod
    def headers(cls) -> dict:
        return {
            "Authorization": f"Bearer {cls.api_key()}",
            "Content-Type": "application/json",
            "HTTP-Referer": ORCAROUTER_APP_URL,
            "X-Title": ORCAROUTER_APP_NAME,
        }

    @classmethod
    def enabled(cls) -> bool:
        provider = (os.environ.get("LLM_PROVIDER") or "").strip().lower()
        if provider == PROVIDER_ID:
            return True
        base = (os.environ.get("OPENAI_BASE_URL") or "").lower()
        return "orcarouter.ai" in base
