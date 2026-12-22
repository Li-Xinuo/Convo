# Roadmap

> 更新：2026-12-23
> 说明：本表只记录**当前真实状态**。「已完成」= 代码里已经有的；「下一步」= 还没开始做。
> 当前任务书：`长记忆任务书 v3.0`（本地文档，不随仓库分发）

## 已完成（Done）

### 架构
- [x] 端口-适配器分离：核心（`core`/`chat`/`memory`/`media`/`tools`/`message_types`/`config`/`clock`/`webui`）与适配层（应用连接）解耦
- [x] 单 agent 工具调用循环（`max_tool_rounds`、剩余轮次提醒、纯文本兜底）
- [x] YAML 配置（缺失/读取失败回退默认值）、白名单、`persona.md` 人设注入
- [x] **统一时刻 `clock.py`**：启动时自推导本地时区（不硬编码、不定位）；数据库存绝对时间、展示/进提示词转本地

### 输入 / 工具
- [x] 多人会话：按 `session_id`（会话容器 / 授权主体）隔离会话与历史
- [x] 多模态输入：文字 / 图片（视觉）/ 文本文件（md、txt、csv 等内联）
- [x] 工具：`send_message`（字符串或数组分条）、`finish`
- [x] 联网工具：`web_search` / `web_fetch`
- [x] 图片内容缓存（`media.db`，md5 内容寻址）：命中缓存复用描述；`view_image` 可取回原图
- [x] 工具调用兜底：模型漏 `tool_calls`（`<invoke>` XML / 裸 JSON 数组）时自动识别并执行

### 记忆 / 界面
- [x] **近期记忆（v3.0-0 已完成）**：PostgreSQL `archive` 库，按 `session_id` 分会话，**原文全量保留**（提示词只取最近 40 条 / 20 轮）；`messages` 表 9 列（含 `batch_pos`）
- [x] **L1 事件目录（v3.0-1）**：`events.py`（`events` 表：summary / entities / source_message_ids / event_time / batch_id / batch_seq / embedding[预留]）；`summary_agent.py` 事件整理 agent —— 每满 `summary_batch_size` 条消息异步整理一批（去噪、解指代、自包含短句）；`batch_id = "{session_id}_{轮次}"`；webui 有 L1 事件目录 tab
- [x] **长记忆 MVP-0**（v2.2）：PostgreSQL + pgvector；`longmem.py`（`facts` / `current_fact` / `supersedes` / `memory_ops`）+ `embed.py`（SiliconFlow BGE-M3，1024 维）
- [x] 长记忆检索注入：`core.run_agent` 每次回复前 `longmem.search` → `chat.build_messages(long_memory=…)`；未配置 / 初始化失败自动禁用
- [x] 可视化 Web UI：L0 原文 messages / L1 事件目录 events 双 tab + 会话筛选 + SSE 实时刷新

### 工程
- [x] `README.md`、`docs/architecture.md`、`config.example.yaml`、`LICENSE`（MIT）、`.gitignore`、`requirements.txt`
- [x] 单元测试（`tests/`）+ GitHub Actions CI（`.github/workflows/ci.yml`）

## 下一步（Next）— v3.0 分层记忆（见《长记忆任务书 v3.0》）

- [ ] **v3.0-1 收尾**：尾批（不足 `summary_batch_size` 条）flush；`events.embedding` 写入（当前预留 NULL）
- [ ] **v3.0-2 长记忆内部独立 agent → 图记忆**：`persons`（节点）+ `relations`（有向带属性边：类型 / 强度 / 状态 / 证据）
- [ ] **v3.0-3 检索注入 + 验收**：`events` 检索注入【过往事件】，与 facts 共存
- [ ] （v2.2 遗留仍有效）MVP-1 自动抽取 / MVP-2 双路 RRF —— 按 v3.0 的输入源（L1 事件目录）推进

## 以后（Future）

- [ ] **RAG（检索增强）** —— 指向 v3.0 的档案层：用 L0 原文库 / L1 事件目录做「长记忆召回不足时翻原文」的检索
- [ ] 人格扩展（人格状态机 / 多人格 / 人格演化）
- [ ] 更多输出模态（图片 / 表情等，需扩展端口协议）
