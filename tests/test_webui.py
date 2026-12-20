"""webui.py 的测试：页面文本和端口（不启动真正的服务器）。"""

import unittest

import webui


class TestWebui(unittest.TestCase):
    def test_html_page_contains_expected_text(self):
        self.assertIn("聊天记录查看器", webui.HTML)
        self.assertIn("/api/messages", webui.HTML)
        self.assertIn("/api/events", webui.HTML)

    def test_port_is_int(self):
        self.assertIsInstance(webui.PORT, int)
        self.assertGreater(webui.PORT, 0)


if __name__ == "__main__":
    unittest.main()
