"""memory.py 的测试：mock 掉 PostgreSQL 连接，验证存/读/序号/角色/完整保留。"""

import unittest
from unittest import mock
from datetime import datetime, timezone

import memory


class _FakeCursor:
    def __init__(self, one=None, many=None):
        self._one = one
        self._many = many if many is not None else []

    def fetchone(self):
        return self._one() if callable(self._one) else self._one

    def fetchall(self):
        return self._many


class _FakeConn:
    """脚本化假连接：execute 依次弹出预设的 cursor。"""

    def __init__(self, cursors):
        self.cursors = list(cursors)
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        if not self.cursors:
            return _FakeCursor()
        return self.cursors.pop(0)


class TestMemory(unittest.TestCase):
    def tearDown(self):
        memory.data_version = 0

    def test_init_db_is_idempotent(self):
        with mock.patch("memory._connect", return_value=_FakeConn([])):
            memory.init_db()
            memory.init_db()

    @mock.patch("clock.fmt_local", return_value="T")
    @mock.patch("memory._connect")
    def test_save_then_load_roundtrip(self, _connect, _fmt):
        save_conn = _FakeConn([_FakeCursor(one=(0,)), _FakeCursor()])
        load_conn = _FakeConn([_FakeCursor(many=[("s1", "你好", None, "2026-12-22 10:00:00")])])
        _connect.side_effect = [save_conn, load_conn]

        memory.save_message("s1", "s1", "你好")
        rows = memory.load_history("s1")

        self.assertEqual(rows, [{"role": "user", "content": "你好", "time": "T"}])
        sql, params = save_conn.executed[1]
        self.assertIn("INSERT", sql)
        # (session_id, session_seq, batch_pos, speaker_id, listener_id, content)
        self.assertEqual(params, ("s1", 1, 1, "s1", None, "你好"))

    @mock.patch("clock.fmt_local", return_value="T")
    @mock.patch("memory._connect")
    def test_assistant_speaker_becomes_role_assistant(self, _connect, _fmt):
        save_conn = _FakeConn([_FakeCursor(one=(0,)), _FakeCursor()])
        load_conn = _FakeConn([_FakeCursor(many=[("assistant", "回复", None, "2026-12-22 10:00:01")])])
        _connect.side_effect = [save_conn, load_conn]

        memory.save_message("s1", "assistant", "回复")
        rows = memory.load_history("s1")

        self.assertEqual(rows[0]["role"], "assistant")
        _, params = save_conn.executed[1]
        self.assertEqual(params[3], "assistant")  # speaker_id 在第 4 个位置

    @mock.patch("memory._connect")
    def test_session_seq_increments(self, _connect):
        conn1 = _FakeConn([_FakeCursor(one=(0,)), _FakeCursor()])
        conn2 = _FakeConn([_FakeCursor(one=(1,)), _FakeCursor()])
        _connect.side_effect = [conn1, conn2]

        memory.save_message("s1", "s1", "a")
        memory.save_message("s1", "s1", "b")

        self.assertEqual(conn1.executed[1][1][1], 1)  # session_seq 第一次
        self.assertEqual(conn2.executed[1][1][1], 2)  # 第二次

    @mock.patch("clock.fmt_local", return_value="T")
    @mock.patch("memory._connect")
    def test_listener_id_returned_only_when_present(self, _connect, _fmt):
        _connect.return_value = _FakeConn([_FakeCursor(many=[("s1", "x", "target", "2026-12-22 10:00:00")])])
        rows = memory.load_history("s1")
        self.assertEqual(rows[0]["listener_id"], "target")

        _connect.return_value = _FakeConn([_FakeCursor(many=[("s1", "x", None, "2026-12-22 10:00:00")])])
        rows2 = memory.load_history("s1")
        self.assertNotIn("listener_id", rows2[0])

    @mock.patch("memory._connect")
    def test_list_sessions(self, _connect):
        _connect.return_value = _FakeConn([_FakeCursor(many=[("s1", 2), ("s2", 1)])])
        self.assertEqual(memory.list_sessions(), [("s1", 2), ("s2", 1)])

    @mock.patch("memory._connect")
    def test_mark_batch_updates_seq_range(self, _connect):
        conn = _FakeConn([])
        _connect.return_value = conn
        memory.mark_batch("s1", 1, 40, "12-51")
        sql, params = conn.executed[0]
        self.assertIn("UPDATE messages SET batch_id", sql)
        self.assertEqual(params, ("12-51", "s1", 1, 40))

    @mock.patch("memory._connect")
    def test_batch_pos_cycles_with_batch_size(self, _connect):
        conn = _FakeConn([_FakeCursor(one=(5,)), _FakeCursor()])
        _connect.return_value = conn
        with mock.patch.dict(memory.CONFIG, {"summary_batch_size": 5}):
            memory.save_message("s1", "s1", "x")
        _, params = conn.executed[1]
        self.assertEqual(params[1], 6)  # session_seq
        self.assertEqual(params[2], 1)  # batch_pos = ((6-1) % 5) + 1

    @mock.patch("memory._connect")
    def test_query_messages_returns_full_rows(self, _connect):
        created = datetime(2026, 12, 22, 10, 0, 0, tzinfo=timezone.utc)
        _connect.return_value = _FakeConn([_FakeCursor(many=[
            (1, "s1", 1, 1, "s1", None, "a", None, created),
        ])])
        rows = memory.query_messages("s1")
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r["session_id"], "s1")
        self.assertEqual(r["role"], "user")
        self.assertEqual(r["content"], "a")
        self.assertEqual(r["session_seq"], 1)
        self.assertEqual(r["batch_pos"], 1)
        self.assertIsNone(r["batch_id"])
        self.assertEqual(r["created_at"], str(created))  # 原始绝对时间，不做本地转换

    def test_data_version_increases_after_write(self):
        before = memory.data_version
        with mock.patch("memory._connect", return_value=_FakeConn([_FakeCursor(one=(0,)), _FakeCursor()])):
            memory.save_message("s1", "s1", "x")
        self.assertGreater(memory.data_version, before)


if __name__ == "__main__":
    unittest.main()
