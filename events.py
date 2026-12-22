#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""L1 事件目录（summary 层）：PostgreSQL archive 库的 events 表。

events 是 L0 messages 的语义索引：每条 summary 是自包含事件短句（指代已解），
用 source_message_ids 回链原文。每满 40 条消息，由事件整理 agent 批量产出。

表结构（v3.0 分层记忆 · 档案层 L1）：
  id                 全局自增
  session_id         会话容器（与 messages.session_id 对齐）
  summary            自包含事件短句
  entities           提到的人/物（jsonb）
  source_message_ids 来源 messages.id 数组（bigint[]）
  event_time         事件发生时间（绝对时间，可空）
  batch_id           这一批的标识 "{session_id}_{第几轮}"（轮次 = ceil(session_seq / summary_batch_size)，如 "123_205"）
  batch_seq          批内第几条（幂等）
  embedding          summary 向量（1024 维；预留，暂不使用，默认 NULL）
  created_at         入库时间（绝对时间）

唯一约束 (batch_id, batch_seq)：同一批重复处理不重复入库。
"""

import json

import psycopg

from config import CONFIG

DIM = CONFIG["embedding_dim"]

data_version = 0  # 每次写入 events 时 +1，供 Web UI 的 SSE 判断「有新数据」


def _bump_version():
    global data_version
    data_version += 1


def _connect():
    return psycopg.connect(CONFIG["archive_dsn"])


def init_db():
    """建表（幂等）+ 确保 vector 扩展存在。"""
    with _connect() as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS events (
                id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                session_id          TEXT NOT NULL,
                summary             TEXT NOT NULL,
                entities            jsonb,
                source_message_ids  BIGINT[],
                event_time          timestamptz,
                batch_id            TEXT NOT NULL,
                batch_seq           INT  NOT NULL,
                embedding           vector({DIM}),
                created_at          timestamptz NOT NULL DEFAULT now(),
                UNIQUE (batch_id, batch_seq)
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id, id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_source ON events USING gin (source_message_ids)")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_events_embedding ON events USING hnsw (embedding vector_cosine_ops)"
        )


def batch_exists(batch_id):
    """这一批是否已经整理过（events 里已有该 batch_id 的行）。"""
    with _connect() as conn:
        row = conn.execute(
            "SELECT EXISTS(SELECT 1 FROM events WHERE batch_id = %s)",
            (str(batch_id),),
        ).fetchone()
    return bool(row[0])


def save_events(session_id, batch_id, events):
    """把一批事件写入 events（幂等：同 (batch_id, batch_seq) 不重复入库）。

    events: [{"summary": str, "source_message_ids": [int, ...],
              "entities": [...], "event_time": ...}, ...]
    batch_seq 按列表顺序从 1 编号。返回实际插入的行数。
    """
    session_id = str(session_id)
    batch_id = str(batch_id)
    inserted = 0
    with _connect() as conn:
        for seq, ev in enumerate(events, 1):
            cur = conn.execute(
                "INSERT INTO events (session_id, summary, entities, source_message_ids, event_time, batch_id, batch_seq) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (batch_id, batch_seq) DO NOTHING",
                (
                    session_id,
                    ev.get("summary"),
                    json.dumps(ev.get("entities"), ensure_ascii=False) if ev.get("entities") is not None else None,
                    list(ev.get("source_message_ids") or []),
                    ev.get("event_time"),
                    batch_id,
                    seq,
                ),
            )
            inserted += cur.rowcount or 0
    if inserted:
        _bump_version()
    return inserted


def list_events(session_id=None):
    """列出 events（完整行）。不传 session_id 返回全部；按 id 升序。"""
    cols = "id, session_id, summary, entities, source_message_ids, event_time, batch_id, batch_seq, embedding, created_at"
    with _connect() as conn:
        if session_id:
            rows = conn.execute(
                f"SELECT {cols} FROM events WHERE session_id = %s ORDER BY id",
                (str(session_id),),
            ).fetchall()
        else:
            rows = conn.execute(f"SELECT {cols} FROM events ORDER BY id").fetchall()
    out = []
    for r in rows:
        out.append({
            "id": r[0],
            "session_id": r[1],
            "summary": r[2],
            "entities": r[3],
            "source_message_ids": r[4],
            "event_time": str(r[5]) if r[5] is not None else None,
            "batch_id": r[6],
            "batch_seq": r[7],
            "embedding": str(r[8]) if r[8] is not None else None,
            "created_at": str(r[9]),
        })
    return out
