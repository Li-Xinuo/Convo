#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用驱动入口（公开）：给定一个适配层实例，跑起 agent 主循环。

本模块不依赖任何具体适配层——adapter 以参数传入，只需实现四个方法：
    start() -> bool
    receive() -> IncomingMessage
    send_texts(user_id, texts)
    stop()

实际启动由私有入口装配具体 adapter 后调用 run()。
"""

import sys

import chat
import core
import events
import longmem
import media
import memory
import summary_agent
import webui
from config import CONFIG, resolve_path

PERSONA_PATH = resolve_path(CONFIG["persona_path"])


def run(adapter):
    """装配 + 驱动循环。adapter 是任意实现上述四方法的对象。"""
    # 装配：初始化核心依赖的本地存储
    memory.init_db()
    events.init_db()
    media.init_db()

    # 装配：长记忆（可选）；初始化失败只禁用，不影响主流程
    try:
        longmem.init_db()
        core.LONGMEM_ENABLED = True
    except Exception as e:
        print(f"[长记忆] 初始化失败，本次运行禁用长记忆：{e}", file=sys.stderr)
        core.LONGMEM_ENABLED = False

    # 装配：通用可视化查看器（读近期记忆库，与平台无关）。
    # 先启动它：其浏览器页面先打开，让适配层的页面后开、位于最上层，方便改设置。
    try:
        webui.start()
        webui.open_browser()
    except OSError as e:
        print(f"[UI] 可视化 UI 启动失败（端口可能被占用）：{e}", file=sys.stderr)

    # 装配：启动应用连接层（其页面后开，位于最上层）
    if not adapter.start():
        print("适配层启动失败，退出。", file=sys.stderr)
        return

    # 装配：核心需要的输入
    persona = chat.load_persona(PERSONA_PATH)
    api_key = chat.get_api_key()
    if not api_key:
        print("错误：未找到 DeepSeek API Key（.env 或环境变量）。", file=sys.stderr)
        return

    summary_api_key = summary_agent.get_api_key()
    if not summary_api_key:
        print("提示：未配置 DEEPSEEK_SUMMARY_API_KEY，L1 事件整理未启用。", file=sys.stderr)

    print("开始监听消息（Ctrl+C 退出）。")

    # 驱动循环
    try:
        while True:
            in_msg = adapter.receive()
            print(f"\n[收到 {in_msg.user_id}] {in_msg.text or '(图片/文件)'}")

            out = core.run_agent(in_msg, persona, api_key)

            if out.texts:
                try:
                    resp = adapter.send_texts(in_msg.user_id, out.texts)
                    print(f"[已发送] sent={resp.get('sent')}")
                except Exception as e:
                    print(f"发送失败：{e}", file=sys.stderr)

            # L1 事件整理（记忆数据库管理 agent）：每满 40 条未整理消息，后台整理一批
            if summary_api_key:
                summary_agent.maybe_summarize_async(in_msg.user_id, summary_api_key)
    except KeyboardInterrupt:
        print("\n正在停止...")
    finally:
        adapter.stop()
        print("已退出。")


if __name__ == "__main__":
    print("这是通用入口，本身不含具体适配层；实际启动由私有入口装配具体 adapter 后调用 run()。")
