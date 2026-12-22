# Changelog / 更新日志

本文件按时间记录项目的重要变更。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

## 2026-12-21 — 长记忆模块（v2.2）

### Added
- `longmem.py`：长记忆 Store（PostgreSQL + pgvector，MVP-0）：`init_db` / `commit_fact` / `update_fact` / `forget` / `list_facts` / `recall` / `search`，按 `scope_id`（user_id）隔离 + `memory_ops` 审计
- `embed.py`：Embedder 接口（`embed` / `embed_batch`）+ SiliconFlow BGE-M3 实现（1024 维）
- 回复前检索注入：`core.run_agent` 按 user_id 检索当前有效事实，经 `chat.build_messages(long_memory=...)` 作为背景注入提示词
- 配置：`postgres_dsn` / `embedding_base_url` / `embedding_model` / `embedding_dim`；`postgres_dsn` 留空或初始化失败 = 自动禁用长记忆，不影响主流程

## 2026-12-20 — 端口-适配器重构（v2.1）

### Added
- `message_types.py`：端口协议（`IncomingMessage` / `OutgoingMessage` / `Image` / `File`）
- `core.py`：Agent 主体（`run_agent(in_msg, persona, api_key) -> OutgoingMessage`）
- 通用驱动 `main.run(adapter)`：适配层作为参数注入，核心不再依赖具体平台

### Changed
- `tools.py`：`send_message` 改为「返回文本列表」，由适配层真正发送
- 配置拆分：`config.py`（通用，公开）+ `app_config.py`（应用连接层，私有）
- 应用连接层模块改名并归入私有层（不上传）
- `webui.py` 归入核心（通用查看器），由通用入口启动

## 2026-12-19 15:40 — 图片缓存 + 联网工具

### Added
- 图片内容缓存（`media.db`）：以图像字节的 md5 内容寻址，保存原图、描述与使用计数；命中缓存时复用描述，`view_image` 可取回原图
- 联网工具 `web_search` / `web_fetch`（DeepSeek 的搜索 / 抓取接口）
- `view_image` 工具（按 md5 取回缓存原图）
- 单元测试（`tests/`）+ GitHub Actions CI（`.github/workflows/ci.yml`）

## 2026-12-19 00:44 — 首次上传（MVP-0）

### Added
- 分层架构：`actions` / `tools` / `chat` / `memory` / `webui` / `config` / `main`
- 多人会话（按 `user_id` 隔离会话与历史）
- 多模态输入：文字 / 图片 / 文本文件
- 单 agent 工具调用：`send_message` / `finish`
- 近期记忆：SQLite（`history.db`），每人保留 20 轮窗口
- 可视化 Web UI + SSE 实时刷新
- YAML 配置与回退默认值、人设（`persona.md`）
- MIT License、README、架构文档、配置模板
