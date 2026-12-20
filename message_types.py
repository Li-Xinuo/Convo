#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""核心类型（端口协议）：agent 与适配层之间交换的数据结构，与平台无关。

这是「端口（Port）」：适配层负责把具体平台的消息归一化成 IncomingMessage，
再把 OutgoingMessage 里的内容真正发出去。核心（core.py）只认识这些类型，
不认识任何具体平台。
"""

from dataclasses import dataclass, field


@dataclass
class Image:
    """一张图片。适配层负责下载好。

    - data_uri：给视觉模型看的 base64；
    - md5：内容哈希，用于去重/缓存 key；
    - mime / data：原图字节，供缓存重新取回（view_image）用。
    """
    data_uri: str
    md5: str = ""
    mime: str = ""
    data: bytes = b""


@dataclass
class File:
    """一个文本文件。适配层负责读取好内容。"""
    name: str
    content: str = ""


@dataclass
class IncomingMessage:
    """一条进入 agent 的消息（平台无关）。"""
    user_id: str
    nickname: str = ""
    text: str = ""
    images: list = field(default_factory=list)   # list[Image]
    files: list = field(default_factory=list)    # list[File]


@dataclass
class OutgoingMessage:
    """agent 要发出去的内容。目前只有文本（按顺序逐条发送）。"""
    texts: list = field(default_factory=list)
