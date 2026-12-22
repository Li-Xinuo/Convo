# Changelog / 更新日志

> 本仓库（Convo）自建立即以「端口-适配器隔离」为起点，与更早的旧仓库历史无关。
> 版本说明：本仓库对外版本号采用 `1.0.x`；本地计划文档（《长记忆任务书》等）中的 `v2.1 / v2.2 / v3.0` 是内部文档版本，二者独立、不一一对应。
> 格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

## [1.0.3] - 2026-12-22 — 长记忆模块（第三版）

### Added
- `longmem.py`：长记忆 Store（PostgreSQL + pgvector）：`facts` / `current_fact` / `supersedes` / `memory_ops`，按 `scope_id`（user_id）隔离 + `memory_ops` 审计
- `embed.py`：Embedder 接口（`embed` / `embed_batch`）+ SiliconFlow BGE-M3 实现（1024 维）
- 回复前检索注入：`core.run_agent` 按 user_id 检索当前有效事实，注入提示词；未配置 PG 时自动禁用
- 配置：`postgres_dsn` / `embedding_base_url` / `embedding_model` / `embedding_dim`
- 测试：`tests/test_embed.py`、`tests/test_longmem.py`

### Changed
- `main.py`：启动时初始化长记忆（失败仅禁用，不影响主流程）
- `.env.example`：新增 `SILICONFLOW_API_KEY`
- `requirements.txt`：新增 `psycopg[binary]`

## [1.0.2] - 2026-12-21 — 图片缓存 + 联网工具 + 测试（第二版）

### Added
- 图片内容缓存（`media.py` / `media.db`，md5 内容寻址）：命中复用描述，`view_image` 取回原图
- 联网工具：`web_search`（搜索）、`web_fetch`（抓取网页正文）
- `view_image` 工具（按 md5 取回缓存原图）
- 单元测试（`tests/`）+ GitHub Actions CI（`.github/workflows/ci.yml`）

## [1.0.1] - 2026-12-20 — 端口-适配器隔离（第一版）

### Added
- `message_types.py`：端口协议（`IncomingMessage` / `OutgoingMessage` / `Image` / `File`）
- `core.py`：Agent 主体（`run_agent(in_msg, persona, api_key) -> OutgoingMessage`）
- `main.py`：通用驱动 `main.run(adapter)`，适配层作为参数注入
- `config.py`：通用配置（平台相关配置移入私有适配层，不上传）
- `chat.py` / `memory.py` / `tools.py`（`send_message` / `finish`）/ `webui.py` / `persona.md` / `config.example.yaml` / README / 架构文档 / MIT License
