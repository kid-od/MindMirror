import unittest

from backend.config import (
    normalize_model_name,
    resolve_grade_model,
    resolve_model_api_key,
    validate_openai_compatible_base_url,
)


class ModelConfigTests(unittest.TestCase):
    def test_resolve_model_api_key_prefers_provider_neutral_name(self):
        environ = {
            "MODEL_API_KEY": " primary-key ",
            "DEEPSEEK_API_KEY": "deepseek-key",
            "ARK_API_KEY": "legacy-key",
        }

        self.assertEqual(resolve_model_api_key(environ), "primary-key")

    def test_resolve_model_api_key_supports_legacy_ark_name(self):
        self.assertEqual(resolve_model_api_key({"ARK_API_KEY": " legacy-key "}), "legacy-key")

    def test_normalize_model_name_removes_terminal_style_artifacts(self):
        self.assertEqual(normalize_model_name(" deepseek-v4-pro[1m] "), "deepseek-v4-pro")
        self.assertEqual(normalize_model_name("\x1b[1mdeepseek-v4-flash\x1b[0m"), "deepseek-v4-flash")

    def test_grade_model_is_normalized(self):
        self.assertEqual(
            resolve_grade_model("deepseek-v4-pro", "deepseek-v4-flash[1m]"),
            "deepseek-v4-flash",
        )

    def test_openai_compatible_base_url_rejects_anthropic_path(self):
        with self.assertRaisesRegex(ValueError, "Anthropic"):
            validate_openai_compatible_base_url("https://api.deepseek.com/anthropic")

    def test_openai_compatible_base_url_accepts_provider_base_urls(self):
        self.assertEqual(
            validate_openai_compatible_base_url("https://api.deepseek.com/"),
            "https://api.deepseek.com",
        )
        self.assertEqual(
            validate_openai_compatible_base_url("https://ark.cn-beijing.volces.com/api/v3"),
            "https://ark.cn-beijing.volces.com/api/v3",
        )


if __name__ == "__main__":
    unittest.main()
