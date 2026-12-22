#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一时刻算法。

- 数据库只存绝对时间（timestamptz）；
- 程序启动时（import 本模块时）自推导本地时区偏移并记录，不靠定位、不硬编码；
- 任何要放进提示词 / 展示的时间，都用 fmt_local() 转成本地时间字符串。
"""

from datetime import datetime, timedelta, timezone


def _derive_local_tz():
    """启动时：用「本地时间」与「UTC 绝对时间」之差算出时区偏移。"""
    local_naive = datetime.now()                                   # 1) 本地时间
    utc_naive = datetime.now(timezone.utc).replace(tzinfo=None)    # 2) 绝对时间
    offset = local_naive - utc_naive                               # 3) 时区偏移（中国 ≈ +8h）
    # 四舍五入到整分钟：两次 now() 有微秒级采样差，截断会差出 1 分钟
    offset = timedelta(minutes=round(offset.total_seconds() / 60))
    return timezone(offset)


LOCAL_TZ = _derive_local_tz()  # 记录这个值


def fmt_local(dt):
    """任意绝对时刻（含从数据库读出的 timestamptz）→ 本地时间字符串。"""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(LOCAL_TZ).strftime("%Y-%m-%d %H:%M:%S")


def now_local_str():
    """当前绝对时刻 → 本地时间字符串。"""
    return fmt_local(datetime.now(timezone.utc))
