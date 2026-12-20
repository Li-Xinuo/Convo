#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""工具调用模块：定义 agent 可用的工具（DeepSeek function calling）。

工具列表：
  send_message → 返回要发送的一条/多条文本（由适配层真正发送）
  finish       → 结束本轮
  其它（memory_* / web_* / send_sticker / get_* 等）暂未实现，后续按需补充。

注意：本模块不再直接发消息（那是适配层的事）；send_message 只把文本装进结果返回。
"""

import json


def _send_message(user_id, args):
    """send_message 工具：返回要发送的文本列表。"""
    messages = args.get("messages", "")
    if isinstance(messages, str):
        return {"texts": [messages]}
    return {"texts": list(messages)}


def _finish(user_id, args):
    """finish 工具：结束本轮，什么都不发。"""
    return {"status": "ok", "note": "本轮结束"}


# 工具注册表：name -> {description, parameters(JSON Schema), execute}
TOOLS = {
    "send_message": {
        "description": "发送消息到当前对话。messages 传字符串=发一条；传数组=分多条发送（更像真人）。",
        "parameters": {
            "type": "object",
            "properties": {
                "messages": {
                    "description": "要发送的内容：字符串=一条；数组=分多条",
                    "oneOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}],
                },
            },
            "required": ["messages"],
        },
        "execute": _send_message,
    },
    "finish": {
        "description": "结束本次处理（表示你看完了、不打算再说话）。",
        "parameters": {
            "type": "object",
            "properties": {
                "summary": {"type": "string", "description": "一句话说明本次决定（只记录给自己看，不会发送）"},
            },
        },
        "execute": _finish,
    },
}


def tool_defs():
    """生成 DeepSeek/OpenAI 兼容的 tools 列表。"""
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": spec["description"],
                "parameters": spec["parameters"],
            },
        }
        for name, spec in TOOLS.items()
    ]


def execute_tool(name, args, user_id=None):
    """执行一个工具调用，返回结果 dict。"""
    spec = TOOLS.get(name)
    if spec is None:
        return {"error": f"未知工具: {name}"}
    try:
        return spec["execute"](user_id, args or {})
    except Exception as e:
        return {"error": str(e)}
