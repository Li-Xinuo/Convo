"""events.py（L1 事件目录）的测试：mock 掉 PostgreSQL 连接，验证建表/幂等/读写。"""

import json
import unittest
from datetime import datetime, timezone
from unittest import mock

import events


class _FakeCursor:
    def __init__(self, one=None, many=None, rowcount=1):
        self._one = one
        self._many = many if many is not None else []
        self.rowcount = rowcount

    def fetchone(self):
        return self._one() if callable(self._one) else self._one

    def fetchall(self):
        return self._many


class _FakeConn:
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


class TestEvents(unittest.TestCase):
    def test_init_db_creates_events_and_vector(self):
        conn = _FakeConn([])
        with mock.patch("events._connect", return_value=conn):
            events.init_db()
            events.init_db()
        sqls = [s for s, _ in conn.executed]
        self.assertTrue(any("CREATE EXTENSION IF NOT EXISTS vector" in s for s in sqls))
        self.assertTrue(any("CREATE TABLE IF NOT EXISTS events" in s for s in sqls))
        self.assertTrue(any("UNIQUE (batch_id, batch_seq)" in s for s in sqls))
        self.assertTrue(any("idx_events_session" in s for s in sqls))
        self.assertTrue(any("idx_events_source" in s for s in sqls))
        self.assertTrue(any("idx_events_embedding" in s for s in sqls))

    @mock.patch("events._connect")
    def test_save_events_assigns_batch_seq(self, _connect):
        conn = _FakeConn([_FakeCursor(rowcount=1), _FakeCursor(rowcount=1)])
        _connect.return_value = conn

        n = events.save_events("s1", "12-51", [
            {"summary": "用户说小张打了小刘", "source_message_ids": [12, 13],
             "entities": [{"name": "小张"}]},
            {"summary": "用户明天要考试", "source_message_ids": [14],
             "event_time": "2026-12-24 09:00:00"},
        ])

        self.assertEqual(n, 2)
        sql, params = conn.executed[0]
        self.assertIn("ON CONFLICT (batch_id, batch_seq) DO NOTHING", sql)
        # 参数顺序: session_id, summary, entities(json), source_message_ids, event_time, batch_id, batch_seq
        self.assertEqual(params[0], "s1")
        self.assertEqual(params[1], "用户说小张打了小刘")
        self.assertEqual(json.loads(params[2]), [{"name": "小张"}])
        self.assertEqual(params[3], [12, 13])
        self.assertIsNone(params[4])
        self.assertEqual(params[5], "12-51")
        self.assertEqual(params[6], 1)

        # 第二条 seq = 2
        self.assertEqual(conn.executed[1][1][6], 2)
        self.assertEqual(conn.executed[1][1][4], "2026-12-24 09:00:00")

    @mock.patch("events._connect")
    def test_save_events_returns_inserted_count(self, _connect):
        # 幂等冲突时 rowcount=0 → 返回实际插入数
        conn = _FakeConn([_FakeCursor(rowcount=0), _FakeCursor(rowcount=1)])
        _connect.return_value = conn
        n = events.save_events("s1", "12-51", [
            {"summary": "a", "source_message_ids": [1]},
            {"summary": "b", "source_message_ids": [2]},
        ])
        self.assertEqual(n, 1)

    @mock.patch("events._connect")
    def test_batch_exists(self, _connect):
        _connect.return_value = _FakeConn([_FakeCursor(one=(True,))])
        self.assertTrue(events.batch_exists("12-51"))

        _connect.return_value = _FakeConn([_FakeCursor(one=(False,))])
        self.assertFalse(events.batch_exists("12-51"))

    @mock.patch("events._connect")
    def test_list_events(self, _connect):
        et = datetime(2026, 12, 21, 0, 0, 0, tzinfo=timezone.utc)
        ct = datetime(2026, 12, 23, 2, 0, 0, tzinfo=timezone.utc)
        _connect.return_value = _FakeConn([_FakeCursor(many=[
            (1, "s1", "小张打了小刘", [{"name": "小张"}], [12, 13], et, "12-51", 1, None, ct),
            (2, "s1", "用户明天考试", None, [14], None, "12-51", 2, "[0.1,0.2]", ct),
        ])])
        rows = events.list_events("s1")
        self.assertEqual(len(rows), 2)
        r = rows[0]
        self.assertEqual(r["session_id"], "s1")
        self.assertEqual(r["summary"], "小张打了小刘")
        self.assertEqual(r["entities"], [{"name": "小张"}])
        self.assertEqual(r["source_message_ids"], [12, 13])
        self.assertEqual(r["event_time"], str(et))
        self.assertEqual(r["batch_id"], "12-51")
        self.assertEqual(r["batch_seq"], 1)
        self.assertIsNone(r["embedding"])
        self.assertEqual(r["created_at"], str(ct))
        self.assertIsNone(rows[1]["event_time"])
        self.assertIsNone(rows[1]["entities"])
        self.assertEqual(rows[1]["embedding"], "[0.1,0.2]")


if __name__ == "__main__":
    unittest.main()
