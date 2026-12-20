#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""记忆模块：用 SQLite 持久化对话历史，按 user_id 分人。

对外只暴露四个函数，其它模块（main.py）通过它们读写历史：
  - init_db()                            建库建表（幂等，可重复调用）
  - load_history(user_id, limit=40)      读某用户最近 limit 条历史
  - save_message(user_id, role, content) 存一条消息
  - trim_history(user_id, keep=40)       只保留最近 keep 条，删除更早的

数据库就是一个 history.db 文件，Python 自带 sqlite3，零依赖。
"""

import os
import sqlite3

# 数据库文件与本模块同目录
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "history.db")


def _connect():
    return sqlite3.connect(DB_PATH)


data_version = 0  # 数据版本号：每次写库 +1，供 Web UI 的 SSE 判断「有新数据」


def _bump_version():
    global data_version
    data_version += 1


def init_db():
    """建表（如果还没有）。"""
    conn = _connect()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS messages (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    TEXT    NOT NULL,   -- 用户 ID
            role       TEXT    NOT NULL,   -- 'user' 或 'assistant'
            content    TEXT    NOT NULL,
            created_at TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_messages_user ON messages(user_id, id)"
    )
    conn.commit()
    conn.close()


def load_history(user_id, limit=40):
    """读某用户最近 limit 条历史，返回 [{role, content, time}]，按时间正序。"""
    conn = _connect()
    rows = conn.execute(
        "SELECT role, content, created_at FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (str(user_id), int(limit)),
    ).fetchall()
    conn.close()
    rows.reverse()  # 最近的在后面，反转成时间正序
    return [{"role": r, "content": c, "time": t} for r, c, t in rows]


def save_message(user_id, role, content):
    """存一条消息（role 为 'user' 或 'assistant'）。"""
    conn = _connect()
    conn.execute(
        "INSERT INTO messages (user_id, role, content) VALUES (?, ?, ?)",
        (str(user_id), role, content),
    )
    conn.commit()
    _bump_version()
    conn.close()


def trim_history(user_id, keep=40):
    """只保留某用户最近 keep 条，删除更早的（20 轮窗口 = 40 条）。"""
    conn = _connect()
    conn.execute(
        "DELETE FROM messages WHERE user_id = ? AND id NOT IN ("
        "SELECT id FROM messages WHERE user_id = ? ORDER BY id DESC LIMIT ?)",
        (str(user_id), str(user_id), int(keep)),
    )
    conn.commit()
    _bump_version()
    conn.close()


def list_users():
    """列出所有用户及其消息条数，返回 [(user_id, count)]。"""
    conn = _connect()
    rows = conn.execute(
        "SELECT user_id, COUNT(*) FROM messages GROUP BY user_id ORDER BY user_id"
    ).fetchall()
    conn.close()
    return [(u, c) for u, c in rows]


def dump_history(user_id):
    """返回某用户全部历史（含 role/content/time），按时间正序。"""
    conn = _connect()
    rows = conn.execute(
        "SELECT role, content, created_at FROM messages WHERE user_id = ? ORDER BY id",
        (str(user_id),),
    ).fetchall()
    conn.close()
    return [{"role": r, "content": c, "time": t} for r, c, t in rows]


def query_messages(user_id=None):
    """查询消息（完整行）。不传 user_id 返回全部；传了只返回该用户的。按 id 升序。"""
    conn = _connect()
    if user_id:
        rows = conn.execute(
            "SELECT id, user_id, role, content, created_at FROM messages WHERE user_id = ? ORDER BY id",
            (str(user_id),),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT id, user_id, role, content, created_at FROM messages ORDER BY id"
        ).fetchall()
    conn.close()
    return [
        {"id": r[0], "user_id": r[1], "role": r[2], "content": r[3], "created_at": r[4]}
        for r in rows
    ]
