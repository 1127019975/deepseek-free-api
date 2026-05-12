# Claude Code 缺失端点补充计划

## 问题分析

从服务器日志发现 Claude Code 引擎向代理发起了以下不存在端点的 POST 请求：
- `POST /plan` → 405 Method Not Allowed
- `POST /` → 405 Method Not Allowed（当前只有 GET / 重定向到 /admin）

这些是 Claude Code 内部通信端点（Plan Mode、Spec Mode 等），Cherry Studio/Trae Solo 的 Claude Code 引擎会探测这些端点。返回 405 会导致 Claude Code 认为 API 不完整而拒绝工作。

## 实施步骤

### 1. 在 `proxy.py` 中新增 Claude Code 兼容端点

在 `GET /` 路由之后，新增以下端点：

| 端点 | 方法 | 说明 | 返回值 |
|---|---|---|---|
| `/` | POST | Claude Code 根路径探测 | 重定向到 /admin |
| `/plan` | POST | Claude Code Plan Mode 端点 | `{"status": "ok", "message": "Plan mode is handled by the client"}` |
| `/plan` | GET | 同上 GET 探测 | 同上 |
| `/spec` | POST | Claude Code Spec Mode 端点 | `{"status": "ok", "message": "Spec mode is handled by the client"}` |
| `/spec` | GET | 同上 GET 探测 | 同上 |
| `/api/claude/v1/messages` | POST | 部分 Claude Code 变体路径 | 转发到 `_anthropic_chat_body` |
| `/api/claude` | POST | Claude API 探测 | `{"status": "ok"}` |

### 2. 修改位置

在 `proxy.py` 的 `@app.get("/")` 路由之后插入新端点（约第 398 行之后）。

### 3. 验证

重启服务器后，用 curl 测试：
```bash
curl -X POST http://127.0.0.1:8000/plan
curl -X POST http://127.0.0.1:8000/
curl http://127.0.0.1:8000/plan
```
预期全部返回 200 而非 405。
