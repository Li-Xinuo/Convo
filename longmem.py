#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""长记忆模块：PostgreSQL + pgvector 唯一真相源（MVP-0）。

表：facts / current_fact / supersedes / memory_ops。
scope_id 即授权主体（当前 = user_id），所有读写都按 scope 隔离。

对外（MVP-0）：
    init_db()
    commit_fact(scope_id, fact, fact_key=None, source_message_id=None)   # 手动写入（ADD-only）
    update_fact(scope_id, fact_key, new_fact, source_message_id=None)    # L2 显式更新（事务替代）
    forget(scope_id, fact_id)                                            # 撤回
    list_facts(scope_id, limit=50)                                       # 列出当前事实
    recall(scope_id, source_message_id=None, limit=50)                   # 翻阅（含历史版本）
    search(scope_id, query, top_k=5)                                     # 向量检索（当前有效）
"""

import json

import psycopg

import embed
from config import CONFIG

DIM = CONFIG["embedding_dim"]


def _connect():
    dsn = CONFIG["postgres_dsn"]
    if not dsn:
        raise RuntimeError("未配置 postgres_dsn，长记忆未启用")
    return psycopg.connect(dsn)


def _vec_str(embedding):
    """把向量 list 转成 pgvector 字面量字符串 '[x,y,...]'。"""
    return "[" + ",".join(str(float(x)) for x in embedding) + "]"


def init_db():
    """建表（幂等）+ 确保 vector 扩展存在。"""
    with _connect() as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS facts (
                id bigserial PRIMARY KEY,
                scope_id text NOT NULL,
                fact_key text NOT NULL,
                fact text NOT NULL,
                source_message_id text,
                status text NOT NULL DEFAULT 'current',
                valid_from timestamptz,
                valid_to timestamptz,
                created_at timestamptz NOT NULL DEFAULT now(),
                embedding vector({DIM})
            )
            """
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS facts_scope_key_id ON facts (scope_id, fact_key, id)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS current_fact (
                scope_id text NOT NULL,
                fact_key text NOT NULL,
                fact_id bigint NOT NULL,
                PRIMARY KEY (scope_id, fact_key),
                FOREIGN KEY (scope_id, fact_key, fact_id)
                    REFERENCES facts(scope_id, fact_key, id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS supersedes (
                old_fact_id bigint NOT NULL,
                new_fact_id bigint NOT NULL,
                scope_id text NOT NULL,
                PRIMARY KEY (old_fact_id, new_fact_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS memory_ops (
                id bigserial PRIMARY KEY,
                op_type text NOT NULL,
                target jsonb,
                args jsonb,
                scope jsonb,
                meta jsonb,
                created_at timestamptz NOT NULL DEFAULT now()
            )
            """
        )


def _audit(conn, op_type, scope_id, meta=None, target=None, args=None):
    conn.execute(
        "INSERT INTO memory_ops (op_type, target, args, scope, meta) VALUES (%s, %s, %s, %s, %s)",
        (
            op_type,
            json.dumps(target, ensure_ascii=False),
            json.dumps(args, ensure_ascii=False),
            json.dumps({"scope_id": scope_id}, ensure_ascii=False),
            json.dumps(meta, ensure_ascii=False),
        ),
    )


def commit_fact(scope_id, fact, fact_key=None, source_message_id=None):
    """手动写入（ADD-only）。同 key 已存在且内容不同 → 写 pending，不覆盖。"""
    scope_id = str(scope_id)
    fact = (fact or "").strip()
    if not fact:
        return {"status": "error", "error": "fact 为空"}
    key = fact_key or fact
    vec = _vec_str(embed.embed(fact))
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, fact FROM facts WHERE scope_id=%s AND fact_key=%s AND id = "
            "(SELECT fact_id FROM current_fact WHERE scope_id=%s AND fact_key=%s)",
            (scope_id, key, scope_id, key),
        ).fetchone()
        if row:
            cur_id, cur_fact = row
            if cur_fact == fact:
                _audit(conn, "exact_dedup", scope_id, {"note": "内容相同，跳过"}, {"fact_id": cur_id})
                return {"status": "dedup", "fact_id": cur_id}
            new_id = conn.execute(
                "INSERT INTO facts (scope_id, fact_key, fact, source_message_id, status, embedding) "
                "VALUES (%s, %s, %s, %s, 'pending', %s::vector) RETURNING id",
                (scope_id, key, fact, source_message_id, vec),
            ).fetchone()[0]
            _audit(conn, "conflict_pending", scope_id, {"note": "同 key 不同内容，待核定"},
                   {"old_fact_id": cur_id, "new_fact_id": new_id})
            return {"status": "pending", "fact_id": new_id}

        new_id = conn.execute(
            "INSERT INTO facts (scope_id, fact_key, fact, source_message_id, status, embedding) "
            "VALUES (%s, %s, %s, %s, 'current', %s::vector) RETURNING id",
            (scope_id, key, fact, source_message_id, vec),
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO current_fact (scope_id, fact_key, fact_id) VALUES (%s, %s, %s)",
            (scope_id, key, new_id),
        )
        _audit(conn, "commit_manual", scope_id, None, {"fact_id": new_id})
        return {"status": "ok", "fact_id": new_id}


def update_fact(scope_id, fact_key, new_fact, source_message_id=None):
    """L2 显式更新：新版本 current、旧版本 superseded、写 supersedes 边、切指针。"""
    scope_id = str(scope_id)
    new_fact = (new_fact or "").strip()
    if not new_fact:
        return {"status": "error", "error": "new_fact 为空"}
    vec = _vec_str(embed.embed(new_fact))
    with _connect() as conn:
        cur = conn.execute(
            "SELECT fact_id FROM current_fact WHERE scope_id=%s AND fact_key=%s",
            (scope_id, fact_key),
        ).fetchone()
        if cur is None:
            return commit_fact(scope_id, new_fact, fact_key=fact_key, source_message_id=source_message_id)
        old_id = cur[0]
        new_id = conn.execute(
            "INSERT INTO facts (scope_id, fact_key, fact, source_message_id, status, embedding) "
            "VALUES (%s, %s, %s, %s, 'current', %s::vector) RETURNING id",
            (scope_id, fact_key, new_fact, source_message_id, vec),
        ).fetchone()[0]
        conn.execute("UPDATE facts SET status='superseded' WHERE id=%s AND scope_id=%s", (old_id, scope_id))
        conn.execute(
            "INSERT INTO supersedes (old_fact_id, new_fact_id, scope_id) VALUES (%s, %s, %s)",
            (old_id, new_id, scope_id),
        )
        conn.execute(
            "UPDATE current_fact SET fact_id=%s WHERE scope_id=%s AND fact_key=%s",
            (new_id, scope_id, fact_key),
        )
        _audit(conn, "conflict_supersede", scope_id,
               {"reason": "explicit_user_update", "experimental": False},
               {"old_fact_id": old_id, "new_fact_id": new_id})
        return {"status": "ok", "fact_id": new_id, "superseded_id": old_id}


def forget(scope_id, fact_id):
    scope_id = str(scope_id)
    with _connect() as conn:
        cur = conn.execute(
            "SELECT fact_key FROM facts WHERE id=%s AND scope_id=%s", (fact_id, scope_id)
        ).fetchone()
        if cur is None:
            return {"status": "error", "error": "范围内找不到该 fact_id"}
        fact_key = cur[0]
        conn.execute("UPDATE facts SET status='revoked' WHERE id=%s", (fact_id,))
        conn.execute(
            "DELETE FROM current_fact WHERE scope_id=%s AND fact_key=%s AND fact_id=%s",
            (scope_id, fact_key, fact_id),
        )
        _audit(conn, "forget", scope_id, None, {"fact_id": fact_id})
        return {"status": "ok", "fact_id": fact_id}


def list_facts(scope_id, limit=50):
    scope_id = str(scope_id)
    with _connect() as conn:
        rows = conn.execute(
            "SELECT f.id, f.fact_key, f.fact, f.created_at FROM facts f "
            "JOIN current_fact cf ON cf.scope_id=f.scope_id AND cf.fact_key=f.fact_key AND cf.fact_id=f.id "
            "WHERE f.scope_id=%s AND f.status='current' AND (f.valid_to IS NULL OR f.valid_to > now()) "
            "ORDER BY f.id DESC LIMIT %s",
            (scope_id, limit),
        ).fetchall()
    return [{"fact_id": r[0], "fact_key": r[1], "fact": r[2], "created_at": str(r[3])} for r in rows]


def recall(scope_id, source_message_id=None, limit=50):
    scope_id = str(scope_id)
    with _connect() as conn:
        if source_message_id is not None:
            rows = conn.execute(
                "SELECT id, fact_key, fact, status, source_message_id, created_at FROM facts "
                "WHERE scope_id=%s AND source_message_id=%s ORDER BY id DESC LIMIT %s",
                (scope_id, source_message_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, fact_key, fact, status, source_message_id, created_at FROM facts "
                "WHERE scope_id=%s ORDER BY id DESC LIMIT %s",
                (scope_id, limit),
            ).fetchall()
    return [{"fact_id": r[0], "fact_key": r[1], "fact": r[2], "status": r[3],
             "source_message_id": r[4], "created_at": str(r[5])} for r in rows]


def search(scope_id, query, top_k=5):
    """向量检索：只返回本 scope、当前有效、未过期的 facts，按余弦相似度排序。"""
    scope_id = str(scope_id)
    query = (query or "").strip()
    if not query:
        return []
    vec = _vec_str(embed.embed(query))
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT f.id, f.fact_key, f.fact, 1 - (f.embedding <=> %s::vector) AS sim
            FROM facts f
            JOIN current_fact cf ON cf.scope_id=f.scope_id AND cf.fact_key=f.fact_key AND cf.fact_id=f.id
            WHERE f.scope_id=%s AND f.status='current'
              AND (f.valid_from IS NULL OR f.valid_from <= now())
              AND (f.valid_to IS NULL OR f.valid_to > now())
            ORDER BY f.embedding <=> %s::vector
            LIMIT %s
            """,
            (vec, scope_id, vec, top_k),
        ).fetchall()
    return [{"fact_id": r[0], "fact": r[2], "score": round(float(r[3]), 4)} for r in rows]
