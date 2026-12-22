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

    def test_html_has_events_view(self):
        self.assertIn("事件目录", webui.HTML)
        self.assertIn("summary", webui.HTML)
        self.assertIn("entities", webui.HTML)
        self.assertIn("source_message_ids", webui.HTML)
        self.assertIn("batch_seq", webui.HTML)
        self.assertIn("batch_pos", webui.HTML)
        self.assertIn("/api/sse", webui.HTML)


if __name__ == "__main__":
    unittest.main()
