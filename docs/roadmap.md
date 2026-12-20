# Roadmap

> 更新：2026-12-20
> 说明：本表只记录**当前真实状态**。「已完成」= 代码里已经有的；「下一步」= 还没开始做。

## 已完成（Done）

### 架构
- [x] 端口-适配器分离：核心（`core`/`chat`/`memory`/`media`/`tools`/`message_types`/`config`/`webui`）与适配层（应用连接）解耦
- [x] 单 agent 工具调用循环（`max_tool_rounds`、剩余轮次提醒、纯文本兜底）
- [x] YAML 配置（缺失/读取失败回退默认值）、白名单、`persona.md` 人设注入

### 输入 / 工具
- [x] 多人会话：按 `user_id` 隔离会话与历史
- [x] 多模态输入：文字 / 图片（视觉）/ 文本文件（md、txt、csv 等内联）
- [x] 工具：`send_message`（字符串或数组分条）、`finish`
- [x] 联网工具：`web_search` / `web_fetch`
- [x] 图片内容缓存（`media.db`，md5 内容寻址）：命中缓存复用描述；`view_image` 可取回原图

### 记忆 / 界面
- [x] 近期记忆：SQLite `history.db`，每人最近 40 条（20 轮）窗口
- [x] 可视化 Web UI：表格 + 用户筛选 + SSE 实时刷新

### 工程
- [x] `README.md`、`docs/architecture.md`、`config.example.yaml`、`LICENSE`（MIT）、`.gitignore`、`requirements.txt`
- [x] 单元测试（`tests/`）+ GitHub Actions CI（`.github/workflows/ci.yml`）

## 下一步（Next）

- [ ] 长记忆模块（跨会话稳定事实，PostgreSQL + pgvector）
- [ ] 更多输出模态（图片 / 表情等，需扩展端口协议）

## 以后（Future）

- [ ] RAG（检索增强）
- [ ] 人格扩展（人格状态机 / 多人格 / 人格演化）
