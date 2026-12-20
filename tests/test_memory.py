"""memory.py 的测试：用临时数据库，验证存/读/裁剪/隔离。"""

import os
import tempfile
import unittest

import memory


class TestMemory(unittest.TestCase):
    def setUp(self):
        self.old_db = memory.DB_PATH
        self.tmp = tempfile.TemporaryDirectory()
        memory.DB_PATH = os.path.join(self.tmp.name, "history.db")
        memory.init_db()

    def tearDown(self):
        memory.DB_PATH = self.old_db
        self.tmp.cleanup()

    def test_init_db_is_idempotent(self):
        memory.init_db()
        memory.init_db()

    def test_save_then_load_roundtrip(self):
        memory.save_message("u1", "user", "你好")
        rows = memory.load_history("u1")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["role"], "user")
        self.assertEqual(rows[0]["content"], "你好")
        self.assertIn("time", rows[0])

    def test_users_are_isolated(self):
        memory.save_message("u1", "user", "A")
        memory.save_message("u2", "user", "B")
        self.assertEqual([r["content"] for r in memory.load_history("u1")], ["A"])
        self.assertEqual([r["content"] for r in memory.load_history("u2")], ["B"])

    def test_load_history_limit_returns_latest_in_order(self):
        for i in range(5):
            memory.save_message("u1", "user", f"m{i}")
        rows = memory.load_history("u1", limit=2)
        self.assertEqual([r["content"] for r in rows], ["m3", "m4"])

    def test_trim_history_keeps_latest(self):
        for i in range(50):
            memory.save_message("u1", "user", f"m{i}")
        memory.trim_history("u1", keep=40)
        rows = memory.load_history("u1", limit=100)
        self.assertEqual(len(rows), 40)
        self.assertEqual(rows[0]["content"], "m10")
        self.assertEqual(rows[-1]["content"], "m49")

    def test_list_users_counts(self):
        memory.save_message("u1", "user", "a")
        memory.save_message("u1", "assistant", "b")
        memory.save_message("u2", "user", "c")
        self.assertEqual(memory.list_users(), [("u1", 2), ("u2", 1)])

    def test_query_messages_filters_and_returns_full_rows(self):
        memory.save_message("u1", "user", "a")
        memory.save_message("u2", "user", "b")
        rows = memory.query_messages("u1")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["content"], "a")
        self.assertEqual(rows[0]["user_id"], "u1")
        self.assertIn("created_at", rows[0])
        self.assertEqual(len(memory.query_messages()), 2)

    def test_dump_history_returns_all(self):
        memory.save_message("u1", "user", "a")
        memory.save_message("u1", "assistant", "b")
        rows = memory.dump_history("u1")
        self.assertEqual([r["role"] for r in rows], ["user", "assistant"])

    def test_data_version_increases_after_write(self):
        before = memory.data_version
        memory.save_message("u1", "user", "x")
        self.assertGreater(memory.data_version, before)


if __name__ == "__main__":
    unittest.main()
