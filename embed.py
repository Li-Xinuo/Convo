#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""嵌入模块：Embedder 接口 + SiliconFlow BGE-M3 实现。

对外：
    embed(text) -> list[float]        单条
    embed_batch(texts) -> list[list[float]]
"""

import json
import os
import urllib.request

from config import CONFIG

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(BASE_DIR, ".env")


def _api_key():
    key = os.environ.get("SILICONFLOW_API_KEY", "").strip()
    if key:
        return key
    if os.path.isfile(ENV_PATH):
        with open(ENV_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                if k.strip() == "SILICONFLOW_API_KEY":
                    return v.strip().strip('"').strip("'")
    return ""


def embed_batch(texts, timeout=60):
    key = _api_key()
    if not key:
        raise RuntimeError("未找到 SILICONFLOW_API_KEY（环境变量或 .env）")
    payload = {"model": CONFIG["embedding_model"], "input": list(texts)}
    req = urllib.request.Request(
        CONFIG["embedding_base_url"],
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + key,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    items = sorted(data["data"], key=lambda x: x.get("index", 0))
    vectors = [it["embedding"] for it in items]
    dim = CONFIG["embedding_dim"]
    for v in vectors:
        if len(v) != dim:
            raise ValueError(f"embedding 维度 {len(v)} != 配置 {dim}")
    return vectors


def embed(text):
    return embed_batch([text])[0]
