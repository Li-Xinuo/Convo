"""tools.py 的测试：工具注册表的结构、错误路径的返回。"""

import unittest

import tools


class TestToolDefs(unittest.TestCase):
    def test_expected_tool_names(self):
        names = {t["function"]["name"] for t in tools.tool_defs()}
        self.assertEqual(
            names,
            {"send_message", "finish", "view_image", "web_search", "web_fetch"},
        )

    def test_each_def_has_schema(self):
        for t in tools.tool_defs():
            self.assertEqual(t["type"], "function")
            fn = t["function"]
            self.assertTrue(fn["name"])
            self.assertIn("parameters", fn)


class TestExecuteTool(unittest.TestCase):
    def test_unknown_tool_returns_error(self):
        self.assertIn("error", tools.execute_tool("no_such_tool", {}, "u1"))

    def test_finish_returns_ok(self):
        self.assertEqual(tools.execute_tool("finish", {}, "u1")["status"], "ok")

    def test_web_search_without_query_returns_error(self):
        self.assertIn("error", tools.execute_tool("web_search", {}, "u1"))

    def test_web_fetch_without_url_returns_error(self):
        self.assertIn("error", tools.execute_tool("web_fetch", {}, "u1"))

    def test_view_image_missing_md5(self):
        self.assertIn("error", tools.execute_tool("view_image", {}, "u1"))

    def test_set_api_key(self):
        old = tools.API_KEY
        try:
            tools.set_api_key("test-key")
            self.assertEqual(tools.API_KEY, "test-key")
        finally:
            tools.API_KEY = old


if __name__ == "__main__":
    unittest.main()
