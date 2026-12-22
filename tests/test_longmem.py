"""longmem.py 的测试：纯函数与核心流程（mock PostgreSQL 连接与 embedding）。"""

import unittest
from unittest import mock

import longmem
from config import CONFIG

DIM = CONFIG["embedding_dim"]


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


class TestVecStr(unittest.TestCase):
    def test_vec_str(self):
        self.assertEqual(longmem._vec_str([1.0, 2.5]), "[1.0,2.5]")


class TestCommitFact(unittest.TestCase):
    def test_empty_fact_returns_error(self):
        self.assertEqual(
            longmem.commit_fact("u1", "   "),
            {"status": "error", "error": "fact 为空"},
        )

    @mock.patch("embed.embed", return_value=[0.0] * DIM)
    @mock.patch("longmem._connect")
    def test_new_fact_returns_ok(self, _connect, _embed):
        conn = _FakeConn([
            _FakeCursor(one=None),
            _FakeCursor(one=(7,)),
            _FakeCursor(),
            _FakeCursor(),
        ])
        _connect.return_value = conn
        result = longmem.commit_fact("u1", "用户叫小明")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["fact_id"], 7)

    @mock.patch("embed.embed", return_value=[0.0] * DIM)
    @mock.patch("longmem._connect")
    def test_same_fact_dedup(self, _connect, _embed):
        conn = _FakeConn([_FakeCursor(one=(5, "用户叫小明"))])
        _connect.return_value = conn
        result = longmem.commit_fact("u1", "用户叫小明")
        self.assertEqual(result, {"status": "dedup", "fact_id": 5})


class TestForget(unittest.TestCase):
    @mock.patch("longmem._connect")
    def test_forget_missing_fact_returns_error(self, _connect):
        conn = _FakeConn([_FakeCursor(one=None)])
        _connect.return_value = conn
        result = longmem.forget("u1", 999)
        self.assertEqual(result["status"], "error")
        self.assertIn("找不到", result["error"])


class TestSearch(unittest.TestCase):
    def test_empty_query_returns_empty(self):
        self.assertEqual(longmem.search("u1", "   "), [])


class TestListFacts(unittest.TestCase):
    @mock.patch("longmem._connect")
    def test_list_facts_formats_rows(self, _connect):
        conn = _FakeConn([
            _FakeCursor(many=[(1, "k", "内容", "2026-01-01 00:00:00+00:00")])
        ])
        _connect.return_value = conn
        rows = longmem.list_facts("u1")
        self.assertEqual(
            rows,
            [{"fact_id": 1, "fact_key": "k", "fact": "内容",
              "created_at": "2026-01-01 00:00:00+00:00"}],
        )


if __name__ == "__main__":
    unittest.main()
