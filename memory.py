#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""记忆模块：用 PostgreSQL（archive 库）持久化对话历史，按 session_id 分会话。

表结构（v3.0 分层记忆 · 档案层 L0）：
  id          全局自增
  session_id  会话容器 / scope（授权主体，当前即会话 ID）
  session_seq 该会话内第几条（1,2,3…，不重置；每 40 条切一块做 summary）
  speaker_id  谁说的（用户=session_id；机器人='assistant'）
  listener_id 对谁说（定向消息预留，当前为 NULL）
  content     内容（图片/文件在此已转成 [图片 id:…] / [文件:…] 文本，原数据在 media.db）
  created_at  绝对时间（timestamptz，内部按 UTC 存）
  batch_id    40 条一批的批号（先 NULL）

时间统一由 clock 模块负责：数据库只存绝对时间，展示/进提示词时用 clock.fmt_local 转本地。
"""

import psycopg

import clock
from config import CONFIG


def _connect():
    return psycopg.connect(CONFIG["archive_dsn"])


data_version = 0  # 数据版本号：每次写库 +1，供 Web UI 的 SSE 判断「有新数据」


def _bump_version():
    global data_version
    data_version += 1


def _role_of(speaker_id):
    """由 speaker_id 反推 role：机器人说的是 assistant，其余是 user。"""
    return "assistant" if str(speaker_id) == "assistant" else "user"


def init_db():
    """建表（幂等）。"""
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                session_id  TEXT NOT NULL,
                session_seq INT  NOT NULL,
                speaker_id  TEXT NOT NULL,
                listener_id TEXT,
                content     TEXT NOT NULL,
                created_at  timestamptz NOT NULL DEFAULT now(),
                batch_id    TEXT
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_messages_session_seq ON messages(session_id, session_seq)")


def save_message(session_id, speaker_id, content, listener_id=None):
    """存一条消息。

    session_id : 会话容器 / scope（授权主体）
    speaker_id : 谁说的（用户 = session_id；机器人 = 'assistant'）
    content    : 内容
    listener_id: 对谁说（私聊传 None）
    session_seq 内部自动 +1。
    """
    session_id = str(session_id)
    speaker_id = str(speaker_id)
    with _connect() as conn:
        row = conn.execute(
            "SELECT COALESCE(MAX(session_seq), 0) FROM messages WHERE session_id = %s",
            (session_id,),
        ).fetchone()
        seq = int(row[0]) + 1
        conn.execute(
            "INSERT INTO messages (session_id, session_seq, speaker_id, listener_id, content) "
            "VALUES (%s, %s, %s, %s, %s)",
            (session_id, seq, speaker_id, listener_id, content),
        )
    _bump_version()


def load_history(session_id, limit=40):
    """读某会话最近 limit 条，返回 [{role, content, time}]（listener_id 非空才带），时间正序。"""
    session_id = str(session_id)
    with _connect() as conn:
        rows = conn.execute(
            "SELECT speaker_id, content, listener_id, created_at "
            "FROM messages WHERE session_id = %s ORDER BY id DESC LIMIT %s",
            (session_id, int(limit)),
        ).fetchall()
    rows = list(rows)
    rows.reverse()
    out = []
    for r in rows:
        item = {"role": _role_of(r[0]), "content": r[1], "time": clock.fmt_local(r[3])}
        if r[2] is not None:
            item["listener_id"] = r[2]
        out.append(item)
    return out


def list_sessions():
    """列出所有会话及其消息条数，返回 [(session_id, count)]。"""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT session_id, COUNT(*) FROM messages GROUP BY session_id ORDER BY session_id"
        ).fetchall()
    return [(r[0], r[1]) for r in rows]


def dump_history(session_id):
    """返回某会话全部历史（role/content/time），时间正序。"""
    session_id = str(session_id)
    with _connect() as conn:
        rows = conn.execute(
            "SELECT speaker_id, content, created_at FROM messages WHERE session_id = %s ORDER BY id",
            (session_id,),
        ).fetchall()
    return [{"role": _role_of(r[0]), "content": r[1], "time": clock.fmt_local(r[2])} for r in rows]


def query_messages(session_id=None):
    """查询消息（完整行）。不传 session_id 返回全部；传了只返回该会话。按 id 升序。"""
    cols = ("id, session_id, session_seq, speaker_id, listener_id, content, batch_id, created_at")
    with _connect() as conn:
        if session_id:
            rows = conn.execute(
                f"SELECT {cols} FROM messages WHERE session_id = %s ORDER BY id",
                (str(session_id),),
            ).fetchall()
        else:
            rows = conn.execute(f"SELECT {cols} FROM messages ORDER BY id").fetchall()
    out = []
    for r in rows:
        out.append({
            "id": r[0], "session_id": r[1], "session_seq": r[2],
            "role": _role_of(r[3]),
            "speaker_id": r[3], "listener_id": r[4],
            "content": r[5], "batch_id": r[6], "created_at": str(r[7]),  # 原始绝对时间（UTC），webui 显示数据库原样
        })
    return out
