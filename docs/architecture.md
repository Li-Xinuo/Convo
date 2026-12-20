# 架构文档

本文档描述项目的整体架构、模块划分、数据流与关键设计决策。

## 一、总体架构：端口-适配器（Ports & Adapters）

项目采用**「核心（大脑）+ 适配层（应用连接）」**的分层，二者通过一组极小的**端口协议**解耦：

```
核心（平台无关，可独立运行/上传）
  core.py / chat.py / memory.py / tools.py / message_types.py / config.py / webui.py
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
| 核心 | `chat.py` | LLM 层：读人设、拼提示词、调 DeepSeek（OpenAI 兼容） |
| 核心 | `memory.py` | 近期记忆（SQLite）：按 `user_id` 隔离的历史读写 |
| 核心 | `tools.py` | 工具调用层：`send_message`（返回文本）/ `finish` |
| 核心 | `message_types.py` | 端口协议：`IncomingMessage` / `OutgoingMessage` / `Image` / `File` |
| 核心 | `config.py` | 通用配置（不含任何平台配置） |
| 核心 | `webui.py` | 对话历史查看器（读 `history.db`，平台无关） |
| 适配层 | `adapter` | 把平台消息归一化为 `IncomingMessage`，把 `texts` 发出去 |

## 二、端口协议（输入/输出类型）

定义在 `message_types.py`，是核心与适配层之间的唯一契约：

```python
@dataclass
class Image:
    data_uri: str      # 已下载好的 base64（适配层负责下载）
    md5: str = ""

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

> 关键边界：核心只认 `data_uri`（图片）和 `content`（文件），**不认识 URL、路径或任何平台特有结构**——下载/读取这类「平台相关」的事由适配层完成。

## 三、依赖方向（单向）

```
run 入口（私有） ──► main.run(adapter) ──► core / chat / memory / tools / config / webui
                       ▲
                       └── adapter（私有）实现 start/receive/send_texts/stop
```

- 公开层（core/chat/memory/tools/message_types/config/webui/main）不 import 任何私有/平台模块；
- `main.run(adapter)` 是纯驱动函数：adapter 作为参数注入，测试时可直接传 mock。

## 四、一次回复的数据流

```
适配层接收平台消息
  → 归一化为 IncomingMessage（下载图片→data_uri、读文本文件→content）
  → core.run_agent(in_msg, persona, api_key)
        ├─ memory.load_history(user_id)      读近期历史
        ├─ chat.build_messages(...)          拼提示词（人设 + 工具说明 + 历史 + 新消息）
        ├─ 工具循环：
        │    chat.call_deepseek(tools=...)
        │      ├─ 模型返回 tool_calls → tools.execute_tool → 结果喂回 → 再问
        │      └─ 模型返回纯文本 → 结束
        └─ memory.save_message / trim        存历史（20 轮窗口）
  → 返回 OutgoingMessage(texts=[...])
适配层把 texts 逐条发出去（分条、延迟、超长切分由适配层按平台约束处理）
```

## 五、数据模型

近期历史为单表 `messages`（SQLite，`history.db`）：

```
id         INTEGER PRIMARY KEY AUTOINCREMENT
user_id    TEXT    NOT NULL   -- 用户 ID
role       TEXT    NOT NULL   -- 'user' / 'assistant'
content    TEXT    NOT NULL
created_at TEXT    NOT NULL
```

每人保留 20 轮（40 条）窗口，更早的由 `trim_history` 裁剪。写库会递增 `data_version`，供 Web UI 的 SSE 判断刷新。

## 六、关键设计决策

1. **端口-适配器分离**：核心与平台解耦，换平台只换适配层；公开仓库不包含任何平台实现。
2. **输入归一化在适配层**：图片以 `data_uri`、文件以 `content` 进入核心，核心不接触平台资源。
3. **`send_message` 工具返回文本、由适配层真正发送**：核心只表达「要发这些」，分条/延迟/长度限制是平台约束，留在适配层。
4. **单 agent 循环，不用主从/多 agent**：短回复 + 人格一致性场景下，单 agent 在时延与质量上均更优。
5. **配置集中在 YAML、密钥在 .env**：`config.yaml` 本地、`config.example.yaml` 提交、`.env` 被忽略。
6. **通用查看器独立**：`webui.py` 只读 `history.db`，与平台无关，由通用入口启动。

## 七、扩展点

- **新增工具**：在 `tools.py` 的 `TOOLS` 登记一行（`description` / `parameters` / `execute`）；
- **新增输入模态**：在 `message_types.py` 加字段 → 适配层填值 → `core.run_agent` 里消费 → `chat.build_messages` 拼进提示词；
- **新增平台**：实现一个 `adapter`（`start/receive/send_texts/stop`），调用 `main.run(adapter)`；
- **新增配置项**：在 `config.py` 的 `DEFAULTS` 加默认值 → `config.example.yaml` 加说明。
