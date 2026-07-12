import re


def extract_model_error_code(message: str) -> int | None:
    text = message or ""
    patterns = (
        r"Error code:\s*(\d{3})",
        r"\bstatus(?:\s+code)?\s*[:=]?\s*(\d{3})\b",
        r"\bHTTP(?:/[0-9.]+)?\s+(\d{3})\b",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return int(match.group(1))
    return None


def _region_hint(base_url: str | None) -> str:
    url = (base_url or "").strip().lower()
    if "dashscope-us.aliyuncs.com" in url:
        return (
            "\n当前 BASE_URL 指向美国地域。阿里云官方文档说明 API Key 按地域区分；"
            "如果你的 key 是北京地域创建的，请改用 "
            "https://dashscope.aliyuncs.com/compatible-mode/v1"
        )
    if "dashscope-intl.aliyuncs.com" in url:
        return (
            "\n当前 BASE_URL 指向新加坡地域。阿里云官方文档说明 API Key 按地域区分；"
            "请确认 key 与地域一致。"
        )
    return ""


def format_model_error_message(error: Exception | str, base_url: str | None = None) -> str:
    message = str(error)
    code = extract_model_error_code(message)

    if "_init_chat_model_helper() missing 1 required positional argument: 'model'" in message:
        return (
            "模型配置缺失：当前没有可用的 MODEL 配置，聊天模型无法初始化。"
            "请在项目根目录的 .env 中补齐 MODEL_API_KEY、MODEL 和 BASE_URL 后重试。"
        )

    if code == 429:
        return (
            "上游模型服务触发限流或额度限制（429）。请检查账号额度、模型状态，或稍后重试。\n"
            f"原始错误：{message}"
        )

    if code in (401, 403):
        return (
            f"上游模型服务认证失败（{code}）。请检查模型密钥、BASE_URL 和 MODEL 是否属于同一服务商。\n"
            f"原始错误：{message}"
            f"{_region_hint(base_url)}"
        )

    if code == 404:
        normalized_base_url = (base_url or "").strip().lower()
        if normalized_base_url.rstrip("/").endswith("/anthropic"):
            return (
                "上游模型接口返回 404：BASE_URL 使用了 Anthropic 协议路径，"
                "但 MindMirror 当前通过 OpenAI 兼容的 Chat Completions 客户端发起请求。"
                "DeepSeek 官方接口请使用 BASE_URL=https://api.deepseek.com；"
                "模型名必须是服务商提供的精确 ID，不能带 [1m] 等终端样式字符。"
            )
        return (
            "上游模型接口返回 404。请检查 BASE_URL 是否为 API 基址、MODEL 是否为该服务商的精确模型 ID，"
            "并确认密钥、地址和模型来自同一服务商。\n"
            f"原始错误：{message}"
        )

    return message
