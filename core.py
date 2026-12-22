#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Agent 主体（核心，与平台无关）：从 IncomingMessage 推理出 OutgoingMessage。

只依赖：chat / memory / tools / media / message_types / config（通用键）。
不依赖任何适配层模块。

公开仓库只上传本层 + 它依赖的通用模块；适配层保持私有。
"""

import json
import re
import sys

import chat
import clock
import longmem
import media
import memory
import tools
from config import CONFIG
from message_types import IncomingMessage, OutgoingMessage

HISTORY_LIMIT = CONFIG["history_limit"]
SHOW_PROMPT = CONFIG["show_prompt"]
MAX_TOOL_ROUNDS = CONFIG["max_tool_rounds"]

# 长记忆开关：由 main.run 初始化成功后置 True；失败保持 False（禁用长记忆，不影响主流程）
LONGMEM_ENABLED = False


def _redact_content(content):
    """打印提示词时截断图片 base64，避免刷屏淹没日志。"""
    if not isinstance(content, list):
        return content
    parts = []
    for b in content:
        if b.get("type") == "image_url":
            url = b["image_url"]["url"]
            if url.startswith("data:"):
                url = url[:48] + "...(base64 已截断)"
            parts.append(f"[image_url: {url}]")
        else:
            parts.append(b.get("text", ""))
    return "\n".join(parts)


def _truncate_text(text, limit=200):
    """超长文本截断为预览（仅影响打印，不影响实际发给模型的内容）。"""
    text = str(text or "")
    if len(text) <= limit:
        return text
    return text[:limit] + f"...（已截断，全文共 {len(text)} 字）"


_INVOKE_RE = re.compile(r'<invoke\s+name=["\']([^"\']+)["\'][^>]*>(.*?)</invoke>', re.DOTALL)
_PARAM_RE = re.compile(r'<parameter\s+name=["\']([^"\']+)["\'][^>]*>(.*?)</parameter>', re.DOTALL)


def _parse_inline_tool(content):
    """模型偶尔把工具调用写进 content（Anthropic <invoke> 或裸 JSON 数组），而非 tool_calls。

    这里兜底解析，返回 (name, args) 或 None。
    """
    if not content:
        return None
    m = _INVOKE_RE.search(content)
    if m:
        name = m.group(1)
        args = {}
        for pm in _PARAM_RE.finditer(m.group(2)):
            v = pm.group(2).strip()
            try:
                args[pm.group(1)] = json.loads(v)
            except Exception:
                args[pm.group(1)] = v
        return name, args
    stripped = content.strip()
    if stripped.startswith("[") and stripped.endswith("]"):
        try:
            val = json.loads(stripped)
            if isinstance(val, list):
                if len(val) == 1 and isinstance(val[0], list):
                    val = val[0]
                if all(isinstance(x, str) for x in val):
                    return "send_message", {"messages": val}
        except Exception:
            pass
    return None


def _apply_tool(messages, name, args, user_id, sent_parts, tool_call_id):
    """执行一个工具调用，把结果回填进 messages；send_message 的文本并入 sent_parts。"""
    tool_result = tools.execute_tool(name, args, user_id)
    image_uri = None
    if isinstance(tool_result, dict):
        image_uri = tool_result.pop("image_data_uri", None)
    if name == "send_message":
        sent_parts.extend(tool_result.get("texts", []))
    print(f"[工具] {name}: {json.dumps(tool_result, ensure_ascii=False)[:120]}")
    messages.append({
        "role": "tool",
        "tool_call_id": tool_call_id,
        "content": json.dumps(tool_result, ensure_ascii=False),
    })
    if image_uri:
        messages.append({
            "role": "user",
            "content": [
                {"type": "text", "text": f"（view_image 返回的原图 md5={args.get('md5', '')}）"},
                {"type": "image_url", "image_url": {"url": image_uri}},
            ],
        })


def run_agent(in_msg, persona, api_key):
    """处理一条消息，返回要发送的内容。

    in_msg: IncomingMessage
    persona: 人设文本
    api_key: LLM API Key
    """
    user_id = str(in_msg.user_id)
    user_label = in_msg.nickname or user_id

    # 联网工具需要 key
    tools.set_api_key(api_key)

    # 图片：内容寻址缓存（md5 → 描述 / 原图）
    images = []        # 本次要送给 LLM 的 data URI（仅未命中缓存的图）
    image_labels = []  # 写进 content 的图片标签
    cache_hits = 0
    new_images = 0
    for img in in_msg.images:
        md5 = img.md5
        if not md5:
            image_labels.append("[图片 id:未知]")
            if img.data_uri:
                images.append(img.data_uri)
            continue

        rec = media.get(md5)
        if rec and rec.get("description"):
            # 命中缓存：只给描述，不送原图
            image_labels.append(f"[图片 id:{md5} 描述:{rec['description']}]")
            media.record_usage(md5, user_id)
            cache_hits += 1
            print(f"[媒体] 命中缓存 md5={md5}")
            continue

        # 未命中：原图送主模型；额外做一次「客观描述」调用并存库
        print(f"[媒体] 未命中缓存 md5={md5} → 原图送主模型 vision")
        images.append(img.data_uri)
        desc = ""
        try:
            desc = chat.describe_image(api_key, img.data_uri)
        except Exception as e:
            print(f"[媒体] 描述生成失败：{e}", file=sys.stderr)
        if desc:
            media.save(md5, img.mime or "image/png", img.data or b"", desc)
            image_labels.append(f"[图片 id:{md5} 描述:{desc}]")
            print(f"[媒体] 新图入库 md5={md5} 描述={desc[:60]}")
        else:
            image_labels.append(f"[图片 id:{md5}]")
            print(f"[媒体] 未拿到描述，本次未入库 md5={md5}")
        media.record_usage(md5, user_id)
        new_images += 1

    # 文本文件
    files = [{"name": f.name, "content": f.content} for f in in_msg.files]

    # 本轮展示文本（存历史用）
    display_parts = [in_msg.text] if in_msg.text else []
    display_parts.extend(image_labels)
    if files:
        display_parts.append("[文件:" + ", ".join(x["name"] for x in files) + "]")
    display_text = " ".join(display_parts) or "[消息]"

    # 给 LLM 的本轮文本 = 原文字 + 图片标签（含缓存描述 / id）
    current_text = in_msg.text
    if image_labels:
        joined = " ".join(image_labels)
        current_text = (current_text + " " + joined) if current_text else joined

    current_time = clock.now_local_str()
    history = memory.load_history(user_id, HISTORY_LIMIT)

    # 长记忆：检索本用户当前有效的事实，作为背景注入提示词（失败只降级，不中断）
    facts = []
    if LONGMEM_ENABLED:
        try:
            facts = longmem.search(user_id, current_text, top_k=5)
        except Exception as e:
            print(f"[长记忆] 检索失败：{e}", file=sys.stderr)
    if facts:
        print(f"[长记忆] 注入 {len(facts)} 条：{facts[0]['fact']}")

    messages = chat.build_messages(
        persona, "", history, current_text, user_label,
        current_time=current_time, images=images, files=files,
        long_memory=facts,
    )

    if SHOW_PROMPT:
        for m in messages:
            content = _redact_content(m["content"])
            if m["role"] == "system":
                content = _truncate_text(content)  # 人设太长，终端只显示开头预览
            print(f"\n[{m['role']}]\n{content}")

    # 工具调用循环
    print("生成回复中...")
    tool_specs = tools.tool_defs()
    sent_parts = []   # 模型通过 send_message 要发送的文字
    reply_text = ""   # 模型未走工具时的最终文本
    reminded = False

    for round_idx in range(MAX_TOOL_ROUNDS):
        rounds_left = MAX_TOOL_ROUNDS - round_idx
        if rounds_left <= 3 and not sent_parts and not reminded:
            messages.append({
                "role": "user",
                "content": f"【系统提醒】工具调用轮次只剩 {rounds_left} 轮。如果你打算回应本次消息，请立刻调用 send_message 把要说的话发出去，不要再调用其它工具。"
            })
            reminded = True
        try:
            result = chat.call_deepseek(api_key, messages, tools=tool_specs)
            msg = result["choices"][0]["message"]
        except Exception as e:
            reply_text = "[出错] " + str(e)
            print(f"调用失败：{e}", file=sys.stderr)
            break

        if msg.get("tool_calls"):
            messages.append({
                "role": "assistant",
                "content": msg.get("content"),
                "tool_calls": msg["tool_calls"],
            })
            for tc in msg["tool_calls"]:
                name = tc["function"]["name"]
                try:
                    args = json.loads(tc["function"].get("arguments") or "{}")
                except Exception:
                    args = {}
                _apply_tool(messages, name, args, user_id, sent_parts, tc.get("id", ""))
            continue

        inline = _parse_inline_tool(msg.get("content"))
        if inline:
            name, args = inline
            messages.append({"role": "assistant", "content": msg.get("content")})
            _apply_tool(messages, name, args, user_id, sent_parts, "inline")
            continue

        reply_text = msg.get("content") or ""
        break

    final_reply = "\n".join(str(x) for x in sent_parts) if sent_parts else reply_text
    print(f"[回复] {final_reply}")

    # 存历史（原文全量保留；session_seq 由 memory 内部维护）
    memory.save_message(user_id, user_id, display_text)
    memory.save_message(user_id, "assistant", final_reply)

    # 输出：优先 send_message 的文本；否则纯文本兜底
    if sent_parts:
        return OutgoingMessage(texts=list(sent_parts))
    if reply_text and not reply_text.startswith("[出错]"):
        return OutgoingMessage(texts=[reply_text])
    return OutgoingMessage(texts=[])
