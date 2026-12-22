"""summary_agent.py 的测试：提示词拼装、JSON 校验、40 条触发与幂等。"""

import json
import os
import unittest
from unittest import mock

import summary_agent


def _rows(n, start_id=101, batch_id=None):
    out = []
    for i in range(n):
        out.append({
            "id": start_id + i,
            "session_id": "s1",
            "session_seq": i + 1,
            "speaker_id": "s1" if i % 2 == 0 else "assistant",
            "content": f"消息{i + 1}",
            "created_at": "2026-12-22 16:00:00+00:00",
            "batch_id": batch_id,
        })
    return out


class TestSummaryAgent(unittest.TestCase):
    def setUp(self):
        # 测试固定 batch_size=40，不依赖本地 config.yaml 的实际值
        p = mock.patch.dict(summary_agent.CONFIG, {"summary_batch_size": 40})
        p.start()
        self.addCleanup(p.stop)

    def test_get_api_key_prefers_env(self):
        with mock.patch.dict(os.environ, {"DEEPSEEK_SUMMARY_API_KEY": "k-env"}):
            self.assertEqual(summary_agent.get_api_key(), "k-env")

    def test_build_messages_has_system_and_full_batch(self):
        batch = _rows(2)
        msgs = summary_agent.build_messages(batch, now="2026-12-23 03:00:00")
        self.assertEqual(msgs[0]["role"], "system")
        self.assertIn("事件整理助手", msgs[0]["content"])
        self.assertIn("JSON", msgs[0]["content"])
        user = msgs[1]["content"]
        self.assertIn("【当前时间】2026-12-23 03:00:00", user)
        self.assertIn("[id=101]", user)
        self.assertIn("[id=102]", user)
        self.assertIn("消息1", user)
        self.assertIn("消息2", user)
        self.assertIn("我：消息2", user)  # speaker_id=assistant → 显示为「我」

    def test_build_messages_includes_context_section(self):
        batch = _rows(1, start_id=201)
        context = _rows(1, start_id=190)
        msgs = summary_agent.build_messages(batch, context=context, now="2026-12-23 03:00:00")
        self.assertIn("【上文参考】", msgs[1]["content"])
        self.assertIn("[id=190]", msgs[1]["content"])

    def test_extract_json_handles_code_fence(self):
        text = '```json\n{"events": []}\n```'
        self.assertEqual(summary_agent._extract_json(text), {"events": []})

    def test_validate_events_drops_bad_source_ids(self):
        raw = [
            {"summary": "好事件", "source_message_ids": [101], "entities": [{"name": "x"}], "event_time": "2026-12-21"},
            {"summary": "未知 id", "source_message_ids": [999]},
            {"summary": "", "source_message_ids": [101]},
            {"summary": "无 id", "source_message_ids": []},
        ]
        out = summary_agent._validate_events(raw, {101, 102})
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["summary"], "好事件")
        self.assertEqual(out[0]["source_message_ids"], [101])

    def test_maybe_summarize_below_40_returns_none(self):
        rows = _rows(39)
        with mock.patch("summary_agent.memory.query_messages", return_value=rows), \
             mock.patch("summary_agent.chat.call_deepseek") as call:
            self.assertIsNone(summary_agent.maybe_summarize("s1", "key"))
            call.assert_not_called()

    def test_maybe_summarize_full_flow(self):
        rows = _rows(40)
        reply = {"events": [{
            "summary": "用户说小张打了小刘",
            "source_message_ids": [101, 102],
            "event_time": "2026-12-21",
            "entities": [{"name": "小张"}],
        }]}
        with mock.patch("summary_agent.memory.query_messages", return_value=rows), \
             mock.patch("summary_agent.events.batch_exists", return_value=False), \
             mock.patch("summary_agent.chat.call_deepseek") as call, \
             mock.patch("summary_agent.events.save_events", return_value=1) as save, \
             mock.patch("summary_agent.memory.mark_batch") as mark:
            call.return_value = {"choices": [{"message": {"content": json.dumps(reply)}}]}
            res = summary_agent.maybe_summarize("s1", "key")

        self.assertEqual(res["batch_id"], "s1_1")
        self.assertEqual(res["generated"], 1)
        self.assertEqual(res["inserted"], 1)
        args, kwargs = save.call_args
        self.assertEqual(args[0], "s1")
        self.assertEqual(args[1], "s1_1")
        self.assertEqual(args[2][0]["summary"], "用户说小张打了小刘")
        mark.assert_called_once_with("s1", 1, 40, "s1_1")

    def test_maybe_summarize_skips_when_events_already_exist(self):
        rows = _rows(40)
        with mock.patch("summary_agent.memory.query_messages", return_value=rows), \
             mock.patch("summary_agent.events.batch_exists", return_value=True), \
             mock.patch("summary_agent.chat.call_deepseek") as call, \
             mock.patch("summary_agent.memory.mark_batch") as mark:
            res = summary_agent.maybe_summarize("s1", "key")
            call.assert_not_called()
            self.assertIsNone(res)
            mark.assert_called_once_with("s1", 1, 40, "s1_1")

    def test_batch_id_format(self):
        # 用户给的例子：size=5, session_id=123, session_seq=1024 → 123_205
        self.assertEqual(summary_agent._batch_id("123", 1024, 5), "123_205")

    def test_marked_batch_skipped_even_without_events(self):
        # 回归：一批产出 0 条事件（全噪音）但已打 batch_id → 不能再重跑
        rows = _rows(40)
        for m in rows:
            m["batch_id"] = "s1_1"
        with mock.patch("summary_agent.memory.query_messages", return_value=rows), \
             mock.patch("summary_agent.events.batch_exists", return_value=False), \
             mock.patch("summary_agent.chat.call_deepseek") as call:
            self.assertIsNone(summary_agent.maybe_summarize("s1", "key"))
            call.assert_not_called()

    def test_empty_events_marks_batch_done(self):
        rows = _rows(40)
        with mock.patch("summary_agent.memory.query_messages", return_value=rows), \
             mock.patch("summary_agent.events.batch_exists", return_value=False), \
             mock.patch("summary_agent.chat.call_deepseek") as call, \
             mock.patch("summary_agent.events.save_events", return_value=0) as save, \
             mock.patch("summary_agent.memory.mark_batch") as mark:
            call.return_value = {"choices": [{"message": {"content": '{"events": []}'}}]}
            res = summary_agent.maybe_summarize("s1", "key")
        self.assertEqual(res["generated"], 0)
        mark.assert_called_once_with("s1", 1, 40, "s1_1")


if __name__ == "__main__":
    unittest.main()
