"""core.py 的测试：内联工具调用解析（模型偶尔漏 tool_calls 时的兜底）。"""

import unittest

import core


class TestParseInlineTool(unittest.TestCase):
    def test_invoke_xml(self):
        content = '<invoke name="send_message"><parameter name="messages">["a", "b"]</parameter></invoke>'
        self.assertEqual(core._parse_inline_tool(content), ("send_message", {"messages": ["a", "b"]}))

    def test_bare_json_array(self):
        # 裸数组，可能还被多包一层
        self.assertEqual(core._parse_inline_tool('["a", "b"]'), ("send_message", {"messages": ["a", "b"]}))
        self.assertEqual(core._parse_inline_tool('[["a", "b"]]'), ("send_message", {"messages": ["a", "b"]}))

    def test_plain_text_returns_none(self):
        self.assertIsNone(core._parse_inline_tool("你好"))
        self.assertIsNone(core._parse_inline_tool(""))
        self.assertIsNone(core._parse_inline_tool(None))


if __name__ == "__main__":
    unittest.main()
