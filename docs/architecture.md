# 架构文档

本文档描述项目的整体架构、模块划分、数据流与关键设计决策。

## 一、总体架构：端口-适配器（Ports & Adapters）

项目采用**「核心（大脑）+ 适配层（应用连接）」**的分层，二者通过一组极小的**端口协议**解耦：

```
核心（平台无关，可独立运行/上传）
  core.py / chat.py / memory.py / events.py / summary_agent.py / media.py / longmem.py / embed.py / clock.py / tools.py / message_types.py / config.py / webui.py
        ▲  IncomingMessage（输入）
        │
        ▼  OutgoingMessage（输出）
适配层（应用连接，按平台实现，不上传）
  adapter：start / receive / send_texts / stop
```

**核心不 import 任何适配层模块**；依赖方向始终是「适配层 → 核心」，公开层零私有引用。

### 模块职责

| 层 | 模块 | 职责 |
| --- | --- | --- |
| 核心 | `core.py` | Agent 主体：`run_agent(in_msg, persona, api_key) -> OutgoingMessage`，驱动工具调用循环 |
| 核心 | `chat.py` | LLM 层：读人设、拼提示词、调 DeepSeek、描述图、联网搜索/抓取 |
| 核心 | `memory.py` | 近期记忆（PostgreSQL `archive` 库）：按 `session_id` 分会话、原文全量保留 |
| 核心 | `events.py` | L1 事件目录（`archive` 库 `events` 表）：summary / entities / source_message_ids / event_time / batch_id / batch_seq / embedding；`init_db` / `save_events` / `list_events` / `batch_exists` |
| 核心 | `summary_agent.py` | L1 事件整理 agent：每满 `summary_batch_size` 条消息（按 session_seq 确定性分批）→ 调 DeepSeek 归纳自包含事件短句 → 写 events → 回填 `messages.batch_id`；异步 |
| 核心 | `media.py` | 图片内容缓存（SQLite）：md5 → 描述/原图/使用计数 |
| 核心 | `longmem.py` | 长期记忆（PostgreSQL + pgvector）：`facts`/`current_fact`/`supersedes`/`memory_ops`；`commit_fact`/`update_fact`/`forget`/`list_facts`/`recall`/`search`，`scope_id` 隔离 + 审计 |
| 核心 | `embed.py` | Embedder 接口（`embed` / `embed_batch`）；首版实现 = SiliconFlow BGE-M3 |
| 核心 | `clock.py` | 统一时刻：启动时自推导本地时区；数据库存绝对时间、展示/进提示词转本地 |
| 核心 | `tools.py` | 工具调用层：`send_message`（返回文本）/ `finish` / `view_image` / `web_search` / `web_fetch` |
| 核心 | `message_types.py` | 端口协议：`IncomingMessage` / `OutgoingMessage` / `Image` / `File` |
| 核心 | `config.py` | 通用配置（不含任何平台配置） |
| 核心 | `webui.py` | 对话历史查看器（读 `archive` 库，平台无关） |
| 适配层 | `adapter` | 把平台消息归一化为 `IncomingMessage`，把 `texts` 发出去 |

## 二、端口协议（输入/输出类型）

定义在 `message_types.py`，是核心与适配层之间的唯一契约：

```python
@dataclass
class Image:
    data_uri: str      # 已下载好的 base64（适配层负责下载）
    md5: str = ""      # 内容哈希，缓存 key
    mime: str = ""     # 原图 mime（缓存用）
    data: bytes = b""  # 原图字节（缓存重新取回用）

@dataclass
class File:
    name: str
    content: str       # 已读好的文本（适配层负责读取）

@dataclass
class IncomingMessage:
    user_id: str
    nickname: str = ""
    text: str = ""
    images: list = []  # list[Image]
    files: list = []   # list[File]

@dataclass
class OutgoingMessage:
    texts: list = []   # 要发送的文本，目前仅文本模态
```

> 关键边界：核心只认 `data_uri`/`md5`/`mime`/`data`（图片）和 `content`（文件），**不认识 URL、路径或任何平台特有结构**——下载/读取这类「平台相关」的事由适配层完成。

## 三、依赖方向（单向）

```
run 入口（私有） ──► main.run(adapter) ──► core / chat / memory / events / summary_agent / media / tools / config / webui
                       ▲
                       └── adapter（私有）实现 start/receive/send_texts/stop
```

- 公开层不 import 任何私有/平台模块；
- `main.run(adapter)` 是纯驱动函数：adapter 作为参数注入，测试时可直接传 mock。

## 四、一次回复的数据流

```
适配层接收平台消息
  → 归一化为 IncomingMessage（下载图片→data_uri+md5+mime+data、读文本文件→content）
  → core.run_agent(in_msg, persona, api_key)
        ├─ 图片：md5 查 media.db
        │     ├─ 命中缓存 → 用描述（不重送原图）
        │     └─ 未命中 → 原图送主模型 + 额外 vision 调用生成描述并入库
        ├─ memory.load_history(session_id)   读近期历史（最近 40 条）
        ├─ longmem.search(user_id, text)     （可选）检索当前有效事实 → 注入【长期记忆】
        ├─ chat.build_messages(...)          拼提示词（人设 + 工具说明 + 历史 + 新消息 + 长期记忆）
        ├─ 工具循环：
        │    chat.call_deepseek(tools=...)
        │      ├─ tool_calls → tools.execute_tool → 结果喂回 → 再问
        │      │    （view_image 会把取回的原图作为图片消息附上）
        │      └─ 纯文本 → 结束
        └─ memory.save_message               存历史（原文全量保留，不再裁剪）
  → 返回 OutgoingMessage(texts=[...])
适配层把 texts 逐条发出去（分条、延迟、超长切分由适配层按平台约束处理）
```

**L1 事件整理（异步）**：`main` 循环在每次回复后调 `summary_agent.maybe_summarize_async(session_id)`；
某会话每满 `summary_batch_size` 条未整理消息 → 事件整理 agent（这一批 + 上一批末尾 4 条上下文）→ 自包含事件短句 → `events` 表 → 回填 `messages.batch_id`。

## 五、数据模型

近期历史为单表 `messages`（PostgreSQL，`archive` 库，原文全量保留）：

```
id          BIGINT IDENTITY PRIMARY KEY
session_id  TEXT    NOT NULL   -- 会话容器 / scope（授权主体）
session_seq INT     NOT NULL   -- 该会话内第几条（不重置）
batch_pos   INT     NOT NULL   -- 该条在本批的第几条（((session_seq-1) % summary_batch_size)+1）
speaker_id  TEXT    NOT NULL   -- 谁说的（用户=session_id；机器人='assistant'）
listener_id TEXT               -- 对谁说（私聊=NULL）
content     TEXT    NOT NULL
created_at  timestamptz NOT NULL DEFAULT now()  -- 绝对时间
batch_id    TEXT               -- 批号 "{session_id}_{轮次}"（轮次 = ceil(session_seq / summary_batch_size)）
```

L1 事件目录为 `events` 表（同一 `archive` 库）：

```
id                  BIGINT IDENTITY PRIMARY KEY
session_id          TEXT NOT NULL
summary             TEXT NOT NULL        -- 自包含事件短句（指代已解）
entities            jsonb                -- 提到的人/物
source_message_ids  BIGINT[]             -- → L0 messages.id
event_time          timestamptz          -- 事件发生时间（可空）
batch_id            TEXT NOT NULL        -- "{session_id}_{轮次}"（ceil(session_seq / summary_batch_size)）
batch_seq           INT NOT NULL         -- 批内第几条 event；UNIQUE (batch_id, batch_seq)
embedding           vector(1024)         -- 预留，当前 NULL
created_at          timestamptz NOT NULL DEFAULT now()
```

图片缓存是独立的 `media.db`（两张表）：

```
media
  md5          TEXT PRIMARY KEY   -- 图片内容的 md5
  mime         TEXT
  data         BLOB               -- 原图字节
  description  TEXT               -- 图片的客观描述
  created_at   TEXT
  last_used_at TEXT
  use_count    INTEGER

media_usage
  md5           TEXT NOT NULL
  user_id       TEXT NOT NULL
  use_count     INTEGER NOT NULL
  first_used_at TEXT NOT NULL
  last_used_at  TEXT NOT NULL
  PRIMARY KEY (md5, user_id)
```

长期记忆（可选）为 PostgreSQL + pgvector（`longmem` 库），四张表：`facts`（事实版本，含 embedding）、`current_fact`（当前指针）、`supersedes`（版本替代边）、`memory_ops`（审计日志）。
## 六、关键设计决策

1. **端口-适配器分离**：核心与平台解耦，换平台只换适配层；公开仓库不包含任何平台实现。
2. **输入归一化在适配层**：图片以 `data_uri`/`md5`、文件以 `content` 进入核心，核心不接触平台资源。
3. **`send_message` 工具返回文本、由适配层真正发送**：核心只表达「要发这些」，分条/延迟/长度限制是平台约束，留在适配层。
4. **图片去重用内容哈希 md5**：同一张图 = 同一个 md5，跨消息稳定；命中缓存复用描述，`view_image` 取回原图。
5. **联网能力走 LLM 的搜索/抓取接口**：`chat.web_search` / `chat.web_fetch`，工具描述提示「先搜，再读最相关网页正文」。
6. **单 agent 循环**：短回复 + 人格一致性场景下，单 agent 在时延与质量上均更优。
7. **配置集中在 YAML、密钥在 .env**：`config.yaml` 本地、`config.example.yaml` 提交、`.env` 被忽略。
8. **长期记忆 MVP-0（可选）**：事实库与近期历史分离；回复前向量 top-k 检索注入；未配置 PG 时自动禁用。当前只接「建库 + 检索注入」，自动写入 / 抽取尚未接入——下一步见 `docs/roadmap.md`（v3.0：L1 事件目录、L2 图记忆）。
9. **分层记忆**：L0 原文（`messages`，全量保留）→ L1 事件目录（`events`，每批 summary、去噪提纯、`source_message_ids` 回链）→ L2 长记忆（`longmem` facts）；L0 与 L1 同在 `archive` 库。

## 七、扩展点

- **新增工具**：在 `tools.py` 的 `TOOLS` 登记一行（`description` / `parameters` / `execute`）；
- **新增输入模态**：在 `message_types.py` 加字段 → 适配层填值 → `core.run_agent` 里消费 → `chat.build_messages` 拼进提示词；
- **新增平台**：实现一个 `adapter`（`start/receive/send_texts/stop`），调用 `main.run(adapter)`；
- **新增配置项**：在 `config.py` 的 `DEFAULTS` 加默认值 → `config.example.yaml` 加说明。
