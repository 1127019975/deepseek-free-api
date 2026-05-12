## What's Changed

### Added
- **Anthropic 模型端点兼容** — 新增 `/anthropic/v1/models`、`/anthropic/v1/chat/completions/models`、`/anthropic/v1/chat/completion/models`、`/v1/messages/models` 等 6 个端点，解决客户端配置 Anthropic 路径时获取不到模型列表的问题
- **工具 Schema 完整注入** — `build_dsml_tool_prompt` 现在输出参数名、类型、描述、`[required]` 标记、`enum` 值，解决模型调用工具时参数类型错误和缺少必填参数的问题

### Fixed
- **SSE 502 错误** — DeepSeek 响应流中的 SSE 注释行（`:` 开头）和 `id:`/`retry:` 行被误判为非法行，累计 3 行触发 `non_sse_response` 错误，现在正确跳过

**Full Changelog**: https://github.com/1127019975/deepseek-free-api/compare/v1.2.0...v1.2.1
