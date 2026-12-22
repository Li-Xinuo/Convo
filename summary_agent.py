#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""记忆数据库管理 agent（L1 事件目录 · 事件整理 agent）。

每个会话（session_id）每累计 40 条「未整理」消息，就起一次本 agent：
  - 提示词第一部分（system）：告诉它要干什么、规则、输出 JSON 格式；
  - 提示词第二部分（user）：这一批对话的完整信息（带 id 的消息行，格式借鉴主 agent 的
    build_messages 历史行）+ 当前时间 + 上一批末尾 K 条上文参考。
  - 输出 JSON → 校验 → 写入 events 表 → 回填 messages.batch_id。
批号 batch_id = "{session_id}_{第几轮}"（轮次 = ceil(session_seq / summary_batch_size)，如 "123_205"），
(batch_id, batch_seq) 幂等。

API Key 独立：环境变量 / .env 的 DEEPSEEK_SUMMARY_API_KEY。
"""

import json
import os
import sys
import threading
from datetime import datetime

import chat
import clock
import events
import memory
from config import CONFIG

CONTEXT_K = 4      # 上一批末尾带几条作为指代上下文


def _batch_size():
    """每批消息条数（config 可配）。"""
    return max(1, int(CONFIG.get("summary_batch_size") or 40))


def _batch_id(session_id, last_seq, batch_size):
    """批号 = "{session_id}_{第几轮}"；轮次 = ceil(session_seq / summary_batch_size)。"""
    batch_no = (int(last_seq) + batch_size - 1) // batch_size
    return f"{session_id}_{batch_no}"


SYSTEM_PROMPT = (
    "你是「事件整理助手」：把一批聊天记录整理成若干条「事件短句」，存入记忆事件目录（供以后回忆检索）。\n"
    "\n"
    "规则：\n"
    "1. 只依据【本批消息】里出现过的内容，不要编造、不要补充没出现过的信息。\n"
    "2. 跳过寒暄、语气词、纯情绪、无信息量的消息（如「你好」「哈哈」「？」「在吗」），不要为它们生成事件（原文仍会保留）。\n"
    "3. 每条事件写成主谓宾清楚、不依赖上下文也能读懂的自包含短句：把「他/她/那个/这个」等指代换成具体的人名或称呼。\n"
    "4. 时间锚定：结合【当前时间】，把「昨天/明天/上周」这类相对时间推成绝对日期（YYYY-MM-DD）。\n"
    "5. source_message_ids：这条事件依据的消息 id 数组，只能取【本批消息】里出现过的 id（整数）。\n"
    "6. entities：事件中提到的人/物，数组，元素形如 {\"name\": \"小张\"}；没有就 []。\n"
    "7. event_time：事件发生的日期/时间（\"YYYY-MM-DD\" 或 \"YYYY-MM-DD HH:MM:SS\"）；不能确定就 null。\n"
    "8. 【上文参考】里的消息只用于理解指代，不要为它们单独生成事件。\n"
    "9. 本批没有值得记录的事件时，输出 {\"events\": []}。\n"
    "\n"
    "只输出一个 JSON 对象（不要解释、不要 markdown 代码块）。字段格式示例（占位符，仅说明格式，禁止照抄）：\n"
    "{\"events\": [{\"summary\": \"<自包含事件短句>\", \"source_message_ids\": [1, 2], "
    "\"event_time\": \"<YYYY-MM-DD 或 null>\", \"entities\": [{\"name\": \"<人名或物名>\"}]}]}"
)


def get_api_key():
    """L1 事件整理 agent 的 DeepSeek API Key：环境变量 > .env 的 DEEPSEEK_SUMMARY_API_KEY。"""
    key = os.environ.get("DEEPSEEK_SUMMARY_API_KEY")
    if key:
        return key
    return chat.load_env(chat.ENV_PATH).get("DEEPSEEK_SUMMARY_API_KEY", "")


def _local_time(s):
    """把数据库里的绝对时间（UTC 字符串）用 clock 转成本地时间字符串（进提示词用）。"""
    if not s:
        return ""
    try:
        return clock.fmt_local(datetime.fromisoformat(str(s)))
    except Exception:
        return str(s)


def _fmt_line(m):
    """一条消息 → 一行提示词文本，格式借鉴主 agent 的历史行：'[时间] 发言人：内容'。"""
    t = chat._short_time(_local_time(m.get("created_at", "")))
    sp = str(m.get("speaker_id", ""))
    sender = "我" if sp == "assistant" else sp
    return f"[id={m.get('id')}] [{t}] {sender}：{m.get('content', '')}"


def build_messages(batch, context=None, now=None):
    """拼事件整理 agent 的提示词：system=任务说明；user=这一批对话的完整信息。"""
    now = now or clock.now_local_str()
    lines = [
        f"【当前时间】{now}",
        "【本批消息】以下是一批聊天记录（按时间排序，其中\"我\"是机器人，其余是发言人标识）；"
        "每行开头的 id 是原文消息编号：",
    ]
    for m in batch:
        lines.append(_fmt_line(m))
    context = context or []
    if context:
        lines.append("")
        lines.append("【上文参考】以下是上一批末尾的几条消息（仅用于理解指代，不要为它们单独生成事件）：")
        for m in context:
            lines.append(_fmt_line(m))
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "\n".join(lines)},
    ]


def _message_text(result):
    msg = (result.get("choices") or [{}])[0].get("message", {})
    return (msg.get("content") or "").strip() or (msg.get("reasoning_content") or "").strip()


def _extract_json(text):
    """从模型返回文本里抠出 JSON 对象（容忍 ```json 代码块）。"""
    text = (text or "").strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    a, b = text.find("{"), text.rfind("}")
    if a != -1 and b > a:
        return json.loads(text[a:b + 1])
    raise ValueError("模型输出不是有效 JSON")


def _clean_event_time(v):
    if v is None:
        return None
    s = str(v).strip()
    if not s or s.lower() == "null":
        return None
    try:
        datetime.fromisoformat(s)
    except ValueError:
        return None
    return s


def _validate_events(raw, allowed_ids):
    """校验事件：summary 非空；source_message_ids 必须是本批里存在的 id。"""
    out = []
    if not isinstance(raw, list):
        return out
    for it in raw:
        if not isinstance(it, dict):
            continue
        summary = str(it.get("summary") or "").strip()
        if not summary:
            continue
        src = it.get("source_message_ids")
        if not isinstance(src, list):
            continue
        ids, bad = [], False
        for x in src:
            try:
                i = int(x)
            except (TypeError, ValueError):
                bad = True
                break
            if i not in allowed_ids:
                bad = True
                break
            if i not in ids:
                ids.append(i)
        if bad or not ids:
            continue
        ents = it.get("entities")
        if not isinstance(ents, list):
            ents = []
        out.append({
            "summary": summary,
            "source_message_ids": ids,
            "entities": ents,
            "event_time": _clean_event_time(it.get("event_time")),
        })
    return out


def maybe_summarize(session_id, api_key=None):
    """会话内每凑满一批（summary_batch_size 条）→ 整理该批并入库。返回结果 dict；无事可做返回 None。"""
    api_key = api_key or get_api_key()
    if not api_key:
        return None
    batch_size = _batch_size()
    rows = memory.query_messages(session_id)  # 按 id 升序
    if not rows:
        return None
    last_seq = int(rows[-1].get("session_seq", 0))
    full_batches = last_seq // batch_size
    if full_batches < 1:
        return None

    for b in range(1, full_batches + 1):
        seq_from = (b - 1) * batch_size + 1
        seq_to = b * batch_size
        batch = [m for m in rows if seq_from <= int(m.get("session_seq", 0)) <= seq_to]
        if len(batch) < batch_size:
            continue  # 异常：该批不完整，跳过
        batch_id = _batch_id(session_id, batch[-1]["session_seq"], batch_size)

        # 已整理过（messages.batch_id 已回填；哪怕这批产出 0 条事件也算）→ 跳过
        if all(m.get("batch_id") for m in batch):
            continue

        # 上次已写 events（可能没来得及回填 messages.batch_id）→ 补标记
        if events.batch_exists(batch_id):
            memory.mark_batch(session_id, seq_from, seq_to, batch_id)
            print(f"[L1] 批 {batch_id} 已有 events，补标记")
            continue

        prior = [m for m in rows if int(m.get("session_seq", 0)) < seq_from]
        context = prior[-CONTEXT_K:] if CONTEXT_K else []

        messages = build_messages(batch, context=context)
        result = chat.call_deepseek(
            api_key, messages,
            model=CONFIG["summary_model"],
            temperature=CONFIG["summary_temperature"],
            max_tokens=CONFIG["summary_max_tokens"],
        )
        text = _message_text(result)
        data = _extract_json(text)
        raw = data.get("events") if isinstance(data, dict) else None
        if not isinstance(raw, list):
            raise ValueError("事件整理输出缺少 events 数组")

        allowed = {int(m["id"]) for m in batch}
        items = _validate_events(raw, allowed)
        if raw and not items:
            raise ValueError("事件整理输出全部未通过校验")

        inserted = events.save_events(session_id, batch_id, items)
        memory.mark_batch(session_id, seq_from, seq_to, batch_id)
        print(f"[L1] 事件整理完成：batch={batch_id} 事件={len(items)} 入库={inserted}")
        return {"batch_id": batch_id, "generated": len(items), "inserted": inserted}

    return None


_lock = threading.Lock()


def maybe_summarize_async(session_id, api_key=None):
    """后台线程触发（不阻塞主流程）；同一时间只跑一个；失败只打印日志。"""
    if not _lock.acquire(blocking=False):
        return None

    def _run():
        try:
            maybe_summarize(session_id, api_key)
        except Exception as e:
            print(f"[L1] 事件整理失败：{e}", file=sys.stderr)
        finally:
            _lock.release()

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return t
