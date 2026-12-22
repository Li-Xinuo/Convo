#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用配置模块：从 config.yaml 读取核心配置，读取失败时用保底默认值。

注意：本模块只含「与平台无关」的核心配置。应用连接层的平台相关配置
（目录、地址等）放在私有的适配层配置中（不上传）。

其它模块这样用：
    from config import CONFIG, resolve_path
    CONFIG["history_limit"]
"""

import os
import sys

import yaml

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.yaml")

# 保底默认值：config.yaml 缺失或读取失败时使用
DEFAULTS = {
    # 机器人
    "whitelist": [],                # 白名单（用户 ID 列表）；空 = 回复所有人
    "history_limit": 40,            # 近期历史条数（20 轮 = 40 条）
    "show_prompt": True,            # 是否打印拼接后的提示词
    # 人设
    "persona_path": "persona.md",   # 人设文档路径（相对项目目录）
    # LLM
    "api_url": "https://api.deepseek.com/chat/completions",
    "model": "deepseek-flash",      # 支持文本 + 图片输入
    "temperature": 0.7,
    "max_tokens": 2048,
    "max_tool_rounds": 10,          # 工具调用最大轮数（防死循环）
    "viewer_port": 8765,            # 可视化 Web UI 端口
    # 长记忆（PostgreSQL + pgvector；postgres_dsn 留空 = 关闭长记忆）
    "postgres_dsn": "",             # 例：postgresql://postgres:YOUR_PASSWORD@127.0.0.1:5433/longmem
    "embedding_base_url": "https://api.siliconflow.cn/v1/embeddings",
    "embedding_model": "BAAI/bge-m3",
    "embedding_dim": 1024,
    # 档案层（原文库 / 事件目录）：近期记忆 messages 所在库；与长记忆库分库
    "archive_dsn": "",               # 例：postgresql://postgres:YOUR_PASSWORD@127.0.0.1:5433/archive
    # L1 事件整理 agent（记忆数据库管理 agent）
    "summary_model": "deepseek-flash",
    "summary_temperature": 0.2,
    "summary_max_tokens": 4096,
    "summary_batch_size": 40,        # 每批多少条消息触发一次 summary（messages.batch_pos 的周期）
}


def resolve_path(p):
    """相对路径解析到项目目录；绝对路径原样返回。"""
    if not p:
        return p
    if os.path.isabs(p):
        return p
    return os.path.join(BASE_DIR, p)


def _load():
    """读取 config.yaml；失败则打印日志并返回保底默认值。"""
    if not os.path.isfile(CONFIG_PATH):
        print(f"[配置] 未找到 {CONFIG_PATH}，使用保底默认值", file=sys.stderr)
        return dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        if not isinstance(data, dict):
            raise ValueError("顶层必须是键值对（字典）")
        merged = dict(DEFAULTS)
        for key, value in data.items():
            if key in DEFAULTS:
                merged[key] = value
        return merged
    except Exception as e:
        print(f"[配置] 读取 {CONFIG_PATH} 失败：{e}，使用保底默认值", file=sys.stderr)
        return dict(DEFAULTS)


CONFIG = _load()
