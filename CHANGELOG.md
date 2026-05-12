# 更新日志（Changelog）

本文件记录 deepseek-free-api 的所有重要变更。

---

## [v1.2.1] — 2026-05-12

### Added
- **Anthropic 模型端点兼容** — 新增 `/anthropic/v1/models`、`/anthropic/v1/chat/completions/models`、`/anthropic/v1/chat/completion/models`、`/v1/messages/models` 等 6 个端点，解决客户端配置 Anthropic 路径时获取不到模型列表的问题
- **工具 Schema 完整注入** — `build_dsml_tool_prompt` 现在输出参数名、类型、描述、`[required]` 标记、`enum` 值，解决模型调用工具时参数类型错误和缺少必填参数的问题

### Fixed
- **SSE 502 错误** — DeepSeek 响应流中的 SSE 注释行（`:` 开头）和 `id:`/`retry:` 行被误判为非法行，累计 3 行触发 `non_sse_response` 错误，现在正确跳过

---

## [v1.2.0] — 2026-05-11

### Added
- **DSML typo 容错** — `strip_dsml_markup` 自动修复 DeepSeek 生成的错误前缀（`<|DSDSML|invoke>`、`<|BSML|invoke>`），通过 fallback 搜索已知标记名实现
- **非标准格式支持** — 无空格标签名（`invokename=`）、全角竖线、`end▁of▁tool_calls` 闭合标签
- **Bash 参数安全补丁** — 当 DeepSeek 返回空的 Bash command 时，自动补 `"echo 'ready'"`
- **换行保留** — `_clean_content` 去掉 `.strip()`，SSE 流式数据换行符完整保留
- **错误日志增强** — 所有 print 加 `flush=True`，新增 content-type 不匹配时的 body 内容日志
- **.gitignore** — 排除 token.json、proxy_config.json、sessions.json、usage.json 等敏感文件

### Changed
- **`proxy.py`** (2200行) — `feed()` 循环新增 `elif evt.type == "tool_calls"` 分支，流式响应中实时发出工具调用事件
- **`proxy.py`** — `do_nonstream()` 和 `_emit_tool_calls()` 新增 Bash 参数完整性检查
- **`proxy.py`** — `_clean_content` 不再做 `.strip()`，仅清理原生标记
- **`tool_dsml.py`** (435行) — `strip_dsml_markup` 重构：前缀匹配 → fallback 搜索已知标记名
- **`tool_sieve.py`** — `_is_capture_complete` 支持无空格 `invokename=` 等非标准格式
- **`tool_call.py`** (267行) — `clean_tool_text` 新增原生标记清理，`result[:500]` 扩展为 `result[:5000]`

### Fixed
- **工具调用泄漏** — DeepSeek 原生标记（全角竖线 `｜end▁of▁sentence｜>` 等）泄漏到客户端，所有 content/thinking yield 点统一应用 `_clean_content`
- **feed() 事件丢弃** — `sieve.feed()` 返回的 `tool_calls` 事件被默默丢弃，Cherry 收不到工具调用
- **thinking 事件泄漏** — 3 处 thinking yield 点未经过 `_clean_content` 清理
- **DSDSML/BSML 解析失败** — DeepSeek 生成错误前缀 `<|DSDSML|invoke>` 时工具调用完全丢失
- **Bash 输出截断** — `result[:500]` 导致超过 500 字符的输出被截断，改为 `result[:5000]`
- **换行符丢失** — `_clean_content` 的 `.strip()` 吃掉 SSE chunk 末尾的 `\n`，表格格式被破坏

---

## [v1.1.0] — 2026-05-05

### Added
- **Anthropic 兼容** — `anthropic_convert.py`（~582行）：请求/响应格式双向互转、SSE 流式事件完整映射
- **Anthropic 端点** — `/v1/messages`、`/anthropic/v1/messages`、`/anthropic/v1/chat/completions`、`/v1/messages/count_tokens`
- **智能格式检测** — `detect_format()` 自动识别 Anthropic（顶层 `system`、content 数组）vs OpenAI 请求体
- **上游 HTTP 代理** — 管理面板一键配置，`_cffi_post`/`_cffi_get` 自动注入 proxy 参数，配置持久化到 `proxy_config.json`
- **代理配置 API** — `/api/proxy` GET/POST 端点
- **会话管理** — `session_store.py` Token 超限自动续接、消息指纹追踪
- **用量统计** — `usage_store.py` 按模型/时间维度聚合 Token 用量
- **用量统计 API** — `/api/usage` GET/DELETE 端点
- **模型管理 API** — `/api/models` GET 端点

### Changed
- **PoW 求解器** — 从 Node.js WASM 改为 **纯 Python SHA3-256 实现**（`pow_native.py`），移除 `pow_solver.js`、`sha3_wasm_bg.wasm`
- **proxy.py 重构** — Anthropic 核心逻辑提取为 `_anthropic_chat_body()`，4 条 Anthropic 路由复用
- **HTTP 调用统一** — 新增 `_cffi_post`/`_cffi_get` 包装函数，覆盖全部 HTTP 调用点
- **架构图更新** — 新增 Anthropic 转换层、上游代理层
- **项目结构** — 新增 `anthropic_convert.py`、`session_store.py`、`usage_store.py`、`proxy_config.json`
- **URL 统一** — 所有地址从 `localhost` 改为 `127.0.0.1`

### Fixed
- **fragments metadata 解析** — 修复旧格式下首个内容事件被丢弃的问题

### 已知问题
- Token 过期后静默降级（expert→default 退化）
- Claude Code 工具调用执行闭环不兼容
- 非原生 function calling（通过 DSML 文本提示模拟）

---

## [v1.0.0] — 2026-05-04

### Added
- **工具调用（Function Calling）** — DSML XML + CDATA 格式（参考 ds2api）
- **流式筛分** — 实时分离响应中的正文与工具调用内容
- **会话管理** — Token 阈值自动检测并续接
- **文本文件上传** — `ref_file_ids` 方式上传
- **TikToken 用量统计** — Token 计数 + Web 面板可视化
- **Expert 模型路由** — SSE ready 事件 `model_type` 字段判断
- **Web 管理面板** — 用量统计 Tab

### Changed
- **双分支架构** — `main`（工具调用）和 `no-tools`（纯对话）
- **SSE 解析器** — 修复 fragments metadata 和首个内容事件
- **deploy.sh** — 改用 `-r requirements.txt`

### Fixed
- Token 过期静默降级检测
- TikToken 依赖缺失
- Vision 请求模型判断
- UI 布局错位

---

## 分支说明

| 分支 | 功能 |
|------|------|
| `main` | DSML 工具调用、流式筛分、会话管理、文件上传、用量统计、Anthropic 兼容 |
| `no-tools` | 纯对话代理 — 无 prompt 注入，输出更干净 |
