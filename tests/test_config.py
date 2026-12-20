"""config.py 的测试：默认值是否齐全、路径解析是否正确。"""

import os
import unittest

import config


class TestConfig(unittest.TestCase):
    def test_defaults_has_required_keys(self):
        required = [
            "whitelist", "history_limit", "show_prompt", "persona_path",
            "api_url", "model", "max_tool_rounds", "viewer_port",
        ]
        for key in required:
            self.assertIn(key, config.DEFAULTS)

    def test_resolve_path_relative_uses_base_dir(self):
        self.assertEqual(
            config.resolve_path("persona.md"),
            os.path.join(config.BASE_DIR, "persona.md"),
        )

    def test_resolve_path_absolute_is_unchanged(self):
        p = os.path.join(config.BASE_DIR, "persona.md")
        self.assertEqual(config.resolve_path(p), p)

    def test_resolve_path_empty(self):
        self.assertEqual(config.resolve_path(""), "")


if __name__ == "__main__":
    unittest.main()
