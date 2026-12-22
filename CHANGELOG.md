# Changelog / 更新日志

> 本仓库（Convo）自建立即以「端口-适配器隔离」为起点，与更早的旧仓库历史无关。
> 版本说明：本仓库对外版本号采用 `v1.x`；本地计划文档（《长记忆任务书》等）中的 `v2.1 / v2.2 / v3.0` 是内部文档版本，二者独立、不一一对应。
> 格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

## v1.1.0 - 2026-12-23 00:50:08 — 短期记忆迁 PostgreSQL

### Changed
- `memory.py`：近期记忆从 SQLite 迁到 PostgreSQL（`archive` 库），按 `session_id` 分会话；`messages` 表改为 `id / session_id / session_seq / speaker_id / listener_id / content / created_at(timestamptz) / batch_id`
- 原文全量保留：去掉 `trim_history`（不再裁剪历史）；`load_history` 仍只取最近 40 条
- `media.py`：时间字段改为 UTC 绝对时间
- `webui.py`：改为读 PostgreSQL，按 `session_id` 维度展示新表结构
- `config.py` / `config.example.yaml`：新增 `archive_dsn`（与长记忆 `postgres_dsn` 分库）

### Added
- `clock.py`：统一时刻算法——启动时自推导本地时区（不硬编码、不定位）；数据库存绝对时间、展示/进提示词时转本地
- 测试：`tests/test_clock.py`、`tests/test_core.py`

### Fixed
- 工具调用兜底：模型偶尔把工具调用写成文本（Anthropic `<invoke>` XML / 裸 JSON 数组）而非 `tool_calls`，现已自动识别并执行，不再漏发给用户

> 说明：本版是「长记忆分层（v3.0）」适配的一小步——先把短期记忆（L0 原文）落到 PostgreSQL；长记忆自动写入 / 抽取仍待后续版本。

## v1.0.3 - 2026-12-22 18:46:21 — 长记忆建库（版本暂存）

### Added
- `longmem.py`：长记忆数据库建库（PostgreSQL + pgvector）：`facts` / `current_fact` / `supersedes` / `memory_ops` 四表
- `embed.py`：Embedder 接口（`embed` / `embed_batch`）+ SiliconFlow BGE-M3 实现（1024 维）
- 回复前检索注入：按 `user_id` 检索事实、拼入提示词（当前仅此；尚未接入自动写入 / 读取逻辑）
- 配置：`postgres_dsn` / `embedding_base_url` / `embedding_model` / `embedding_dim`
- 测试：`tests/test_embed.py`、`tests/test_longmem.py`

### Changed
- `main.py`：启动时初始化长记忆（失败仅禁用，不影响主流程）
- `.env.example`：新增 `SILICONFLOW_API_KEY`
- `requirements.txt`：新增 `psycopg[binary]`

> 说明：本版为**版本暂存**——长记忆只完成「建库 + 检索拼入提示词」，自动写入 / 抽取尚未实现。长记忆实现方案已调整，向 v3.0 分层记忆靠齐，**下一步是升级近期记忆模块**（见 `docs/roadmap.md`）。

## v1.0.2 - 2026-12-21 02:13:03 — 图片缓存 + 联网工具 + 测试

### Added
- 图片内容缓存（`media.py` / `media.db`，md5 内容寻址）：命中复用描述，`view_image` 取回原图
- 联网工具：`web_search`（搜索）、`web_fetch`（抓取网页正文）
- `view_image` 工具（按 md5 取回缓存原图）
- 单元测试（`tests/`）+ GitHub Actions CI（`.github/workflows/ci.yml`）

## v1.0.1 - 2026-12-20 21:22:46 — 端口-适配器隔离

### Added
- `message_types.py`：端口协议（`IncomingMessage` / `OutgoingMessage` / `Image` / `File`）
- `core.py`：Agent 主体（`run_agent(in_msg, persona, api_key) -> OutgoingMessage`）
- `main.py`：通用驱动 `main.run(adapter)`，适配层作为参数注入
- `config.py`：通用配置（平台相关配置移入私有适配层，不上传）
- `chat.py` / `memory.py` / `tools.py`（`send_message` / `finish`）/ `webui.py` / `persona.md` / `config.example.yaml` / README / 架构文档 / MIT License
