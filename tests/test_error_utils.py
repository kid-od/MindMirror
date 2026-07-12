import unittest

from backend.error_utils import extract_model_error_code, format_model_error_message


class ModelErrorMessageTests(unittest.TestCase):
    def test_extracts_common_http_status_formats(self):
        self.assertEqual(extract_model_error_code("Error code: 404"), 404)
        self.assertEqual(extract_model_error_code("status code: 401"), 401)
        self.assertEqual(extract_model_error_code("HTTP/1.1 429 Too Many Requests"), 429)

    def test_explains_deepseek_anthropic_protocol_mismatch(self):
        message = format_model_error_message(
            "Error code: 404 - Not Found",
            "https://api.deepseek.com/anthropic",
        )

        self.assertIn("Anthropic", message)
        self.assertIn("https://api.deepseek.com", message)
        self.assertIn("[1m]", message)


if __name__ == "__main__":
    unittest.main()
