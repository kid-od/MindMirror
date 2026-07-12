import os
import re
from collections.abc import Mapping
from urllib.parse import urlsplit


_URL_WITH_ENV_PREFIX_RE = re.compile(r"^[A-Z0-9_]+=(https?://.+)$", re.IGNORECASE)
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_TRAILING_STYLE_MARKER_RE = re.compile(r"(?:\[[0-9;]*m\]?)+$", re.IGNORECASE)
MODEL_API_KEY_ENV_NAMES = ("MODEL_API_KEY", "DEEPSEEK_API_KEY", "ARK_API_KEY")
DEFAULT_CORS_ORIGINS = ["http://127.0.0.1:8000", "http://localhost:8000"]


def normalize_base_url(value: str | None) -> str | None:
    if value is None:
        return None

    cleaned = value.strip()
    if not cleaned:
        return None

    match = _URL_WITH_ENV_PREFIX_RE.match(cleaned)
    if match:
        return match.group(1)

    return cleaned


def validate_openai_compatible_base_url(value: str | None) -> str | None:
    """Validate a base URL used by LangChain's OpenAI-compatible client."""
    normalized = normalize_base_url(value)
    if not normalized:
        return None

    parsed = urlsplit(normalized)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("BASE_URL 不是有效的 HTTP(S) 地址，请检查 .env 配置。")

    path = parsed.path.rstrip("/").lower()
    if path.endswith("/anthropic") or path.endswith("/messages"):
        raise ValueError(
            "BASE_URL 当前指向 Anthropic 协议，但 MindMirror 使用 OpenAI 兼容的 Chat Completions 客户端。"
            "使用 DeepSeek 官方接口时请改为 https://api.deepseek.com；"
            "使用火山方舟时请改为 https://ark.cn-beijing.volces.com/api/v3。"
        )
    if path.endswith("/chat/completions"):
        raise ValueError("BASE_URL 应填写 API 基址，不要包含 /chat/completions 端点。")

    return normalized.rstrip("/")


def resolve_model_api_key(environ: Mapping[str, str] | None = None) -> str | None:
    """Resolve provider credentials while preserving the legacy ARK_API_KEY name."""
    source = environ if environ is not None else os.environ
    for name in MODEL_API_KEY_ENV_NAMES:
        value = source.get(name)
        if value and value.strip():
            return value.strip()
    return None


def normalize_model_name(value: str | None) -> str | None:
    """Remove terminal formatting artifacts accidentally copied into model IDs."""
    if value is None:
        return None

    cleaned = _ANSI_ESCAPE_RE.sub("", value).strip()
    cleaned = _TRAILING_STYLE_MARKER_RE.sub("", cleaned).strip()
    return cleaned or None


def resolve_grade_model(model: str | None, grade_model: str | None, default: str = "qwen3.6-plus") -> str:
    """Resolve the model used by the RAG relevance grader."""
    for candidate in (grade_model, model, default):
        normalized = normalize_model_name(candidate)
        if normalized:
            return normalized

    return default


def parse_cors_origins(value: str | None) -> list[str]:
    origins = [item.strip() for item in (value or "").split(",") if item.strip()]
    return origins or list(DEFAULT_CORS_ORIGINS)
