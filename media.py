#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""媒体缓存模块：图片内容寻址缓存（独立 SQLite 库 media.db）。

表：
  media        — 一行一张图：md5 / 原图字节 / 描述 / 使用统计
  media_usage  — 每个用户对某张图的使用计数

该库独立于近期记忆库；时间字段存绝对时间（UTC，ISO8601 带 Z）。
"""

import base64
import os
import sqlite3

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "media.db")


def _connect():
    return sqlite3.connect(DB_PATH)


def init_db():
    conn = _connect()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS media (
            md5          TEXT PRIMARY KEY,
            mime         TEXT,
            data         BLOB,
            description  TEXT,
            created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
            last_used_at TEXT,
            use_count    INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS media_usage (
            md5           TEXT NOT NULL,
            user_id       TEXT NOT NULL,
            use_count     INTEGER NOT NULL DEFAULT 0,
            first_used_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
            last_used_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
            PRIMARY KEY (md5, user_id)
        )
        """
    )
    conn.commit()
    conn.close()


def get(md5):
    """取一条媒体记录；没有返回 None。"""
    conn = _connect()
    row = conn.execute(
        "SELECT md5, mime, data, description FROM media WHERE md5 = ?",
        (str(md5),),
    ).fetchone()
    conn.close()
    if not row:
        return None
    return {"md5": row[0], "mime": row[1], "data": row[2], "description": row[3]}


def save(md5, mime, data, description):
    """存一张新图（md5 已存在时只更新描述）。"""
    conn = _connect()
    conn.execute(
        """
        INSERT INTO media (md5, mime, data, description)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(md5) DO UPDATE SET description = excluded.description
        """,
        (str(md5), mime, data, description),
    )
    conn.commit()
    conn.close()


def record_usage(md5, user_id):
    """某用户使用了这张图：该用户计数 +1，图的总计数 +1。"""
    conn = _connect()
    conn.execute(
        """
        INSERT INTO media_usage (md5, user_id, use_count)
        VALUES (?, ?, 1)
        ON CONFLICT(md5, user_id) DO UPDATE SET
            use_count = media_usage.use_count + 1,
            last_used_at = strftime('%Y-%m-%dT%H:%M:%SZ','now')
        """,
        (str(md5), str(user_id)),
    )
    conn.execute(
        "UPDATE media SET use_count = use_count + 1, last_used_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE md5 = ?",
        (str(md5),),
    )
    conn.commit()
    conn.close()


def to_data_uri(rec):
    """把一条 media 记录转成 data URI；没有原图字节返回 None。"""
    data = rec.get("data") if rec else None
    if not data:
        return None
    mime = rec.get("mime") or "image/png"
    return "data:" + mime + ";base64," + base64.b64encode(data).decode("ascii")
