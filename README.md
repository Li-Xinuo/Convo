# Convo

一个**通用、多模态、基于 DeepSeek 的聊天 Agent 框架**。核心（大脑）与「应用连接层（adapter）」彻底分离：核心不依赖任何具体聊天平台，只通过一组极小的消息协议与适配层对接——**换平台只换适配层，核心一行不改**。

## 特性

- **多模态输入**：文本 / 图片（视觉理解）/ 文本文件（md、txt、csv 等内联进提示词）
- **图片内容缓存**：以图片字节的 md5 做内容寻址（独立 `media.db`），重复图复用描述、省 token；需要看细节时用 `view_image` 取回原图
- **联网工具**：`web_search`（搜索）+ `web_fetch`（抓取网页正文）
- **单 agent 工具调用**：`send_message`、`finish`、`view_image`、`web_search`、`web_fetch`
- **近期记忆**：PostgreSQL 持久化（`archive` 库），按会话隔离，**原文全量保留**（提示词只取最近 20 轮 / 40 条）
- **L1 事件目录（summary 层）**：每满 `summary_batch_size`（默认 40）条消息，事件整理 agent 异步归纳成自包含事件短句（`events` 表），经 `source_message_ids` 回链原文
- **长期记忆（可选，MVP-0）**：PostgreSQL + pgvector 事实库（`facts` 等四表），回复前向量检索注入提示词；自动写入 / 抽取尚未接入主流程（下一步见 [docs/roadmap.md](docs/roadmap.md)）
- **可视化 Web UI**：浏览器查看记忆库（L0 原文 messages / L1 事件目录 events 双 tab + 会话筛选 + SSE 实时刷新）
- **YAML 配置**：配置集中管理，缺失/读取失败自动回退默认值
- **平台无关**：核心只认「消息进出」协议，不依赖任何具体平台

## 架构总览

核心与适配层通过「端口（Port）」解耦：

```
┌─────────────────────── 核心（公开，平台无关）───────────────────────┐
│  core.py        从 IncomingMessage 推理出 OutgoingMessage            │
│  chat.py        拼提示词 + 调 LLM + 描述图 + 联网搜索/抓取          │
│  memory.py      近期记忆（PostgreSQL · archive）                     │
│  events.py      L1 事件目录（summary 层 · events）                   │
│  summary_agent.py  事件整理 agent（每批消息 → 事件短句）            │
│  media.py       图片内容缓存（media.db）                             │
│  longmem.py     长期记忆（PostgreSQL + pgvector，可选）              │
│  embed.py       Embedding（SiliconFlow BGE-M3）                     │
│  clock.py       统一时刻（绝对时间 ↔ 本地时间）                      │
│  tools.py       工具定义（send_message/finish/view_image/web_*）    │
│  message_types.py  端口协议（IncomingMessage / OutgoingMessage）      │
│  config.py      通用配置                                             │
│  webui.py       对话历史查看器                                       │
└──────────────────────────────────────────────────────────────────────┘
          ▲ 输入 IncomingMessage        │ 输出 OutgoingMessage
          │                             ▼
┌─────────────────────── 适配层（应用连接，按平台实现）─────────────────┐
│  adapter 只需实现四个方法：start / receive / send_texts / stop        │
└──────────────────────────────────────────────────────────────────────┘
```

- 适配层把「某平台的一条消息」归一化成 `IncomingMessage`，并把 `OutgoingMessage.texts` 真正发出去；
- 核心完全不认识平台：图片以 `data_uri` 传入、文件以已读好的文本 `content` 传入。

## 输入 / 输出协议

定义在 `message_types.py`：

| 类型 | 字段 |
| --- | --- |
| `IncomingMessage` | `user_id`、`nickname`、`text`、`images`（`data_uri`+`md5`+`mime`+`data`）、`files`（`name`+`content`） |
| `OutgoingMessage` | `texts`（要发送的文本列表，目前仅文本模态） |

## 快速开始

### 前置条件

- Python 3.12+
- 一个 LLM API Key（默认 DeepSeek，`chat.py` 用 OpenAI 兼容格式，改配置即可换）
- 本地 PostgreSQL + pgvector（Docker）：近期记忆（`archive` 库）必需；长期记忆（`longmem` 库）可选
- （可选）长期记忆的 embedding：SiliconFlow API Key

### 安装依赖

```powershell
pip install -r requirements.txt
```

### 配置

1. 复制 `.env.example` 为 `.env`，填入 `DEEPSEEK_API_KEY`（可选：`SILICONFLOW_API_KEY` 给长记忆 embedding，`DEEPSEEK_SUMMARY_API_KEY` 给 L1 事件整理 agent）；
2. 复制 `config.example.yaml` 为 `config.yaml`，按需修改（`model` / `temperature` / `persona_path` / 近期记忆 `archive_dsn` / 长记忆 `postgres_dsn` / L1 `summary_batch_size` 等）；
3. 在 `persona.md` 里写人设。

### 用法一：直接调用核心（无需适配层）

```python
from message_types import IncomingMessage
import core

out = core.run_agent(
    IncomingMessage(user_id="u1", nickname="小明", text="在吗"),
    persona="你是一个友好的助手。",
    api_key="sk-你的key",
)
print(out.texts)   # → 例如 ["在的"]
```

### 用法二：接入你的平台（实现一个 adapter）

适配层只需实现四个方法，然后交给通用驱动 `main.run(adapter)`：

```python
class MyAdapter:
    def start(self) -> bool: ...          # 建立连接，成功返回 True
    def receive(self) -> IncomingMessage: # 阻塞取一条消息
    def send_texts(self, user_id, texts): # 发送文本
    def stop(self): ...                   # 关闭连接

import main
main.run(MyAdapter())
```

驱动循环由 `main.run` 完成：`receive()` → `core.run_agent()` → `send_texts()`。

## 项目结构

```text
Convo/
├── main.py            # 通用驱动：run(adapter)（不含具体平台）
├── core.py            # Agent 主体：IncomingMessage → OutgoingMessage
├── chat.py            # LLM 层：提示词 + 调用 + 描述图 + 联网
├── memory.py          # 近期记忆（PostgreSQL · archive）
├── events.py          # L1 事件目录（archive.events）
├── summary_agent.py   # 事件整理 agent（每批消息 → summary）
├── media.py           # 图片内容缓存（SQLite）
├── longmem.py         # 长期记忆（PostgreSQL + pgvector，可选）
├── embed.py           # Embedding 接口 + SiliconFlow BGE-M3 实现
├── clock.py           # 统一时刻：绝对时间 ↔ 本地时间
├── tools.py           # 工具调用层
├── message_types.py   # 端口协议（输入/输出类型）
├── config.py          # 通用配置
├── config.example.yaml# 配置模板
├── webui.py           # 对话历史查看器
├── persona.md         # 人设文档
├── docs/              # 架构文档
└── .env.example       # API Key 模板
```

> 适配层不在此仓库——按平台自行实现上述四方法即可接入。

## 许可证

[MIT License](LICENSE)

## 更新日志

> 本仓库对外版本号为 `v1.x`；本地《长记忆任务书》等计划文档中的 `v2.1 / v2.2 / v3.0` 是内部文档版本，二者独立。完整明细见 [CHANGELOG.md](CHANGELOG.md)。
> 回退记录：`v1.1.2`（L2 长记忆）已于 2026-12-24 回退，当前版本回到 `v1.1.1`。

### v1.1.1 - 2026-12-23 04:05:42 — L1 事件目录（summary 层）+ 事件整理 agent

- 新增 `events.py`（L1 事件目录：`events` 表）+ `summary_agent.py`（事件整理 agent，每满 `summary_batch_size` 条消息异步整理一批）
- `messages` 新增 `batch_pos`（消息在本批的第几条）；`batch_id` 改为 `"{session_id}_{轮次}"`
- webui 新增「L1 · 事件目录」tab；配置新增 `summary_*`；`.env` 新增 `DEEPSEEK_SUMMARY_API_KEY`

### v1.1.0 - 2026-12-23 00:50:08 — 短期记忆迁 PostgreSQL

- `memory.py` 从 SQLite 迁到 PostgreSQL（`archive` 库），按 `session_id` 分会话、**原文全量保留**
- 新增 `clock.py`（统一时刻）、`core.py` 工具调用兜底解析
- `webui.py` 改读 PostgreSQL；`media.py` 时间改 UTC；配置新增 `archive_dsn`

### v1.0.3 - 2026-12-22 18:46:21 — 长记忆建库（版本暂存）

- 新增 `longmem.py`（PostgreSQL + pgvector 长记忆**建库**：`facts` / `current_fact` / `supersedes` / `memory_ops` 四表）+ `embed.py`（SiliconFlow BGE-M3，1024 维）
- 回复前按 `user_id` 检索事实、拼入提示词（当前仅此；尚未接入自动写入 / 读取逻辑）
- 新增长记忆配置与测试（`tests/test_embed.py`、`tests/test_longmem.py`）

> 本版为版本暂存；长记忆实现方案已向 v3.0 分层记忆靠齐，下一步升级近期记忆模块。

### v1.0.2 - 2026-12-21 02:13:03 — 图片缓存 + 联网工具 + 测试

- 图片内容缓存（`media.py`，md5 内容寻址）；`view_image` 取回原图
- 联网工具：`web_search` / `web_fetch`
- 单元测试（`tests/`）+ GitHub Actions CI

### v1.0.1 - 2026-12-20 21:22:46 — 端口-适配器隔离

- `message_types.py` 端口协议（`IncomingMessage` / `OutgoingMessage` / `Image` / `File`）
- `core.py` Agent 主体（`run_agent` → `OutgoingMessage`）
- `main.run(adapter)` 通用驱动；通用 `config.py`（平台配置移入私有适配层）
