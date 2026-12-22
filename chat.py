#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LLM 模块：读人设、拼提示词、调用 DeepSeek。

对外函数：
  - get_api_key(api_key_arg=None)                      取 API Key（三级优先级）
  - load_persona(path)                                 读人设文档
  - build_messages(persona, setting, history, current) 拼装 messages
  - call_deepseek(api_key, messages, ...)              调 DeepSeek 生成回复

只依赖 Python 标准库。
"""

import json
import os
import time
import urllib.error
import urllib.request

from config import CONFIG

API_URL = CONFIG["api_url"]
SEARCH_URL = "https://api.deepseek.com/v1/tools/search"
FETCH_URL = "https://api.deepseek.com/v1/tools/fetch"
DEFAULT_MODEL = CONFIG["model"]
DEFAULT_TEMPERATURE = CONFIG["temperature"]
DEFAULT_MAX_TOKENS = CONFIG["max_tokens"]

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_PATH = os.path.join(BASE_DIR, ".env")

# 工具说明：告诉模型「文本输出只是思考、要发言必须调工具」
TOOL_INSTRUCTION = (
    "【工具说明】\n"
    "你的文本输出只是思考过程，【不会直接发送出去】。要发言必须调用工具：\n"
    "- send_message：发一条传字符串；想分多条传数组（如 [\"在的\", \"叫我干嘛\"]），数组里每个元素是一条完整消息，不要用空格假装分条；\n"
    "- finish：结束本轮、什么都不发。\n"
    "本轮不打算说话时调用 finish，或直接不再调用任何工具。"
)


def load_env(path):
    """从 .env 文件读取简单的 KEY=VALUE。"""
    if not os.path.isfile(path):
        return {}
    env = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def get_api_key(api_key_arg=None):
    """API Key 优先级：参数 > 环境变量 DEEPSEEK_API_KEY > 项目内 .env。"""
    if api_key_arg:
        return api_key_arg
    key = os.environ.get("DEEPSEEK_API_KEY")
    if key:
        return key
    return load_env(ENV_PATH).get("DEEPSEEK_API_KEY", "")


def load_persona(path):
    """读人设文档，返回去首尾空白的文本；文件不存在返回空串。"""
    if not os.path.isfile(path):
        return ""
    with open(path, "r", encoding="utf-8") as f:
        return f.read().strip()


def build_messages(persona, setting, history, current, user_label, bot_label="我", current_time="", images=None, files=None, long_memory=None):
    """拼装 messages。

    - persona / setting 合并为 system 消息；
    - history 拍平成一段文本，作为一条 user 消息；
    - long_memory 作为一条「长期记忆背景」user 消息注入；
    - current + images + files 作为最后一条 user 消息；有图片时 content 是多模态数组。
    """
    persona = (persona or "").strip()
    setting = (setting or "").strip()

    system_parts = []
    if persona:
        system_parts.append("【基础人设】\n" + persona)
    if setting:
        system_parts.append("【本对话基础设定】\n" + setting)
    system_parts.append(TOOL_INSTRUCTION)

    messages = []
    if system_parts:
        messages.append({"role": "system", "content": "\n\n".join(system_parts)})

    # 历史（纯文本）
    if history:
        lines = ['【已读信息】以下是本次会话的聊天记录（按时间排序，其中"我"是机器人，对方是用户）：']
        for item in history:
            t = _short_time(item.get("time", ""))
            role = item.get("role")
            content = item.get("content", "")
            sender = bot_label if role == "assistant" else user_label
            lines.append(f"[{t}] {sender}：{content}")
        messages.append({"role": "user", "content": "\n".join(lines)})

    # 长期记忆（本 scope 当前有效的事实，作为背景参考）
    long_memory = long_memory or []
    if long_memory:
        lm_lines = ["【长期记忆】以下是关于这位用户、你已知且当前有效的长期事实（仅作背景参考，相关时才用，不要逐条复述）："]
        for i, f in enumerate(long_memory, 1):
            lm_lines.append(f"{i}. {f['fact'] if isinstance(f, dict) else f}")
        messages.append({"role": "user", "content": "\n".join(lm_lines)})

    # 新消息（文本 + 可选图片 + 可选文件）
    current = (current or "").strip()
    images = images or []
    files = files or []
    if current or images or files:
        # 发送者占位
        if current:
            sender_text = current
        elif files:
            sender_text = "[文件:" + ", ".join(f["name"] for f in files) + "]"
        elif images:
            sender_text = "[图片]"
        else:
            sender_text = ""
        lines = [
            "【新消息】以下是你需要回复的最新消息：",
            f"[{_short_time(current_time)}] {user_label}：{sender_text}",
        ]
        for f in files:
            lines.append(f"\n[文件内容：{f['name']}]\n{f['content']}")
        text_part = "\n".join(lines)
        if images:
            content = [{"type": "text", "text": text_part}]
            for img in images:
                content.append({"type": "image_url", "image_url": {"url": img}})
            messages.append({"role": "user", "content": content})
        else:
            messages.append({"role": "user", "content": text_part})

    return messages


def _short_time(t):
    """把 'YYYY-MM-DD HH:MM:SS' 截成 'MM-DD HH:MM'。"""
    s = str(t or "")
    return s[5:16] if len(s) >= 16 else s


def call_deepseek(api_key, messages, model=DEFAULT_MODEL, temperature=DEFAULT_TEMPERATURE, max_tokens=DEFAULT_MAX_TOKENS, tools=None):
    """调 DeepSeek 生成回复，返回结果 JSON。"""
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    if tools:
        payload["tools"] = tools
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + api_key,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        body = resp.read().decode("utf-8")
    return json.loads(body)


IMAGE_DESCRIBE_PROMPT = (
    "请客观、完整地描述这张图片，供以后回忆和检索使用。"
    "只写你能直接看到的内容（主体、场景、文字、风格等），"
    "不要评价、不要猜测、不要编造。用简体中文，1~3 句。"
)


def describe_image(api_key, data_uri):
    """对一张图做「客观描述」的 vision 调用，返回描述文本。

    间歇性空返回时重试（最多 3 次）；若模型把文本放在 reasoning_content
    （思考模式）而非 content，也一并取用。
    """
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": IMAGE_DESCRIBE_PROMPT},
                {"type": "image_url", "image_url": {"url": data_uri}},
            ],
        }
    ]
    for attempt in range(3):
        try:
            result = call_deepseek(api_key, messages, temperature=0.2, max_tokens=2000)
            msg = (result.get("choices") or [{}])[0].get("message", {})
            text = (msg.get("content") or "").strip() or (msg.get("reasoning_content") or "").strip()
            if text:
                return text
        except Exception:
            pass
        if attempt < 2:
            time.sleep(1)
    return ""


def _post_json(url, api_key, payload, timeout=60):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + api_key,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def web_search(api_key, query, count=5, need_content=False):
    """调用 DeepSeek Search 接口，返回结构化搜索结果。"""
    return _post_json(SEARCH_URL, api_key, {"query": query, "count": count, "need_content": need_content})


def web_fetch(api_key, url):
    """调用 DeepSeek Fetch 接口，抓取网页返回 Markdown 正文。"""
    return _post_json(FETCH_URL, api_key, {"url": url})
