"""chat.py 的测试：提示词拼装、.env 解析、短时间格式化（不联网）。"""

import os
import tempfile
import unittest

import chat


class TestBuildMessages(unittest.TestCase):
    def test_persona_goes_to_system_with_tool_instruction(self):
        msgs = chat.build_messages("人设内容", "", [], "你好", "u")
        self.assertEqual(msgs[0]["role"], "system")
        self.assertIn("人设内容", msgs[0]["content"])
        self.assertIn("send_message", msgs[0]["content"])

    def test_current_text_is_last_user_message(self):
        msgs = chat.build_messages("p", "", [], "你好", "user1")
        self.assertEqual(msgs[-1]["role"], "user")
        self.assertIn("你好", msgs[-1]["content"])

    def test_history_text_is_included(self):
        history = [{"role": "user", "content": "旧消息", "time": "2026-12-19 12:00:00"}]
        msgs = chat.build_messages("p", "", history, "新消息", "u")
        text = "\n".join(m["content"] for m in msgs if isinstance(m["content"], str))
        self.assertIn("旧消息", text)

    def test_images_produce_multimodal_content(self):
        msgs = chat.build_messages(
            "p", "", [], "看图", "u", images=["data:image/png;base64,AAAA"]
        )
        last = msgs[-1]
        self.assertIsInstance(last["content"], list)
        kinds = [c.get("type") for c in last["content"]]
        self.assertIn("image_url", kinds)
        self.assertIn("text", kinds)

    def test_files_content_is_inlined(self):
        msgs = chat.build_messages(
            "p", "", [], "", "u", files=[{"name": "a.txt", "content": "FILE-CONTENT"}]
        )
        self.assertIn("FILE-CONTENT", msgs[-1]["content"])

    def test_short_time(self):
        self.assertEqual(chat._short_time("2026-12-19 12:00:00"), "12-19 12:00")
        self.assertEqual(chat._short_time(""), "")


class TestLoadEnv(unittest.TestCase):
    def test_parses_keys_ignores_comments_and_quotes(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, ".env")
            with open(p, "w", encoding="utf-8") as f:
                f.write("# comment\n\nFOO=bar\nQUOTED=\"hello world\"\nSINGLE='x'\n")
            env = chat.load_env(p)
        self.assertEqual(env["FOO"], "bar")
        self.assertEqual(env["QUOTED"], "hello world")
        self.assertEqual(env["SINGLE"], "x")
        self.assertNotIn("# comment", env)

    def test_missing_file_returns_empty_dict(self):
        self.assertEqual(
            chat.load_env(os.path.join(tempfile.gettempdir(), "no-such-env-file-xyz")),
            {},
        )


if __name__ == "__main__":
    unittest.main()
