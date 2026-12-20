#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""工具调用模块：定义 agent 可用的工具（DeepSeek function calling）。

工具列表：
  send_message → 返回要发送的一条/多条文本（由适配层真正发送）
  finish       → 结束本轮
  view_image   → 按 md5 取回缓存图片原图
  web_search   → 联网搜索
  web_fetch    → 抓取网页正文

注意：本模块不再直接发消息（那是适配层的事）；send_message 只把文本装进结果返回。
"""

import json

import chat
import media


API_KEY = ""


def set_api_key(key):
    """core 每轮注入 DeepSeek API Key，供联网工具使用。"""
    global API_KEY
    API_KEY = key


def _send_message(user_id, args):
    """send_message 工具：返回要发送的文本列表。"""
    messages = args.get("messages", "")
    if isinstance(messages, str):
        return {"texts": [messages]}
    return {"texts": list(messages)}


def _finish(user_id, args):
    """finish 工具：结束本轮，什么都不发。"""
    return {"status": "ok", "note": "本轮结束"}


def _view_image(user_id, args):
    """view_image 工具：取出缓存的图片原图（data URI）供模型查看。"""
    md5 = str(args.get("md5", "") or "").strip()
    if not md5:
        return {"error": "缺少 md5"}
    rec = media.get(md5)
    if not rec:
        return {"error": f"找不到图片 {md5}"}
    uri = media.to_data_uri(rec)
    if not uri:
        return {"error": f"图片 {md5} 没有缓存原图"}
    return {"status": "ok", "md5": md5, "note": "原图已附在下面", "image_data_uri": uri}


def _web_search(user_id, args):
    """web_search 工具：联网搜索网页。"""
    query = str(args.get("query", "") or "").strip()
    if not query:
        return {"error": "缺少 query"}
    count = int(args.get("count") or 5)
    try:
        data = chat.web_search(API_KEY, query, count=count)
    except Exception as e:
        return {"error": f"搜索失败：{e}"}
    results = []
    for r in data.get("results", []) or []:
        results.append({
            "title": r.get("title"),
            "url": r.get("url"),
            "snippet": r.get("snippet"),
            "summary": r.get("summary"),
            "authority": r.get("authority"),
            "date": r.get("date"),
        })
    if not results:
        return {"results": [], "note": "没有搜到结果"}
    return {"results": results}


def _web_fetch(user_id, args):
    """web_fetch 工具：抓取指定网页，返回 Markdown 正文。"""
    url = str(args.get("url", "") or "").strip()
    if not url:
        return {"error": "缺少 url"}
    try:
        data = chat.web_fetch(API_KEY, url)
    except Exception as e:
        return {"error": f"抓取失败：{e}"}
    content = (data.get("content") or "").strip()
    return {"title": data.get("title") or "", "url": url, "content": content[:4000]}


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
    "view_image": {
        "description": (
            "查看某张已缓存图片的原图。重复收到的图片，系统通常只给文字描述；"
            "如果你觉得描述不够、需要看清细节，可调用本工具按 md5 调出原图查看。"
            "md5 就是消息里 [图片 id:xxx] 的 id。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "md5": {"type": "string", "description": "图片内容哈希（[图片 id:xxx] 的 id）"},
            },
            "required": ["md5"],
        },
        "execute": _view_image,
    },
    "web_search": {
        "description": (
            "联网搜索网页，返回标题/链接/摘要/权威度等结构化结果。"
            "需要实时信息、查资料、查某个项目/库的最新情况时用它。"
            "query 支持 site:github.com、\"精确短语\"、after:2025 等搜索语法。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "搜索词（支持 site:、\"短语\"、after: 等语法）"},
                "count": {"type": "integer", "description": "返回条数，1~50，默认 5"},
            },
            "required": ["query"],
        },
        "execute": _web_search,
    },
    "web_fetch": {
        "description": (
            "抓取指定网页，返回 Markdown 正文。搜索到候选后，用它打开最相关的网页读正文，别只看摘要。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "要抓取的网页地址（http/https）"},
            },
            "required": ["url"],
        },
        "execute": _web_fetch,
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
