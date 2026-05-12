# DeepSeek Free API Proxy

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)
[![FastAPI](https://img.shields.io/badge/FastAPI-teal)](https://fastapi.tiangolo.com/)

将 **DeepSeek 网页端免费对话**（chat.deepseek.com）反代为 **OpenAI 兼容 API + Anthropic 兼容 API**，支持工具调用（Function Calling）、动态模型发现、PoW 自动求解、Token 自动刷新、上游 HTTP 代理。

本项目所修改代码均为ai完成，不含任何一句人工代码，望周知！

[zhangjiabo522](https://github.com/zhangjiabo522) — 大力感谢热心群友为 Vision 功能修改测试提供模型Token算力

> **参考项目：** [NIyueeE/ds-free-api](https://github.com/NIyueeE/ds-free-api)（Rust 版），本项目为 Python 重写。
> Rust 原版使用浏览器自动化（Playwright/Chrome），本 Python 版改为**纯 HTTP 转发**（curl\_cffi 模拟 Chrome TLS 指纹），资源占用更低。

## 目录

- [特性](#特性)
- [架构](#架构)
- [快速开始](#快速开始)
- [配置凭证](#配置凭证)
- [API 使用](#api-使用)
- [模型系统](#模型系统)
- [工具调用详解](#工具调用详解)
- [PoW 求解机制](#pow-求解机制)
- [上游 HTTP 代理](#上游-http-代理)
- [Token 自动刷新](#token-自动刷新)
- [管理命令](#管理命令)
- [项目结构](#项目结构)
- [配置参考](#配置参考)
- [依赖](#依赖)
- [限制与已知问题](#限制与已知问题)
- [常见问题](#常见问题)
- [许可与致谢](#许可与致谢)

## 特性

- **OpenAI 完全兼容** — 标准 `/v1/chat/completions`（流式/非流式）、`/v1/models`、`/v1/models/{id}`、`/v1/models/refresh` 端点
- **Anthropic 兼容** — `/v1/messages`、`/anthropic/v1/messages`、`/anthropic/v1/chat/completions` 端点，请求/响应格式双向自动转换，SSE 流式事件映射
- **智能格式检测** — `/v1/chat/completions` 自动识别 Anthropic 或 OpenAI 请求体（检测顶层 `system` 字段、content 数组格式等）
- **工具调用（Function Calling）** — DSML XML + CDATA 格式（参照 ds2api），流式筛分实时分离正文/工具调用 + fallback 全量解析
- **动态模型发现** — 启动时自动探测 DeepSeek 官方模型列表，每小时自动刷新
- **PoW 自动求解** — 纯 Python SHA3-256 实现（`pow_native.py`），无需 Node.js
- **Token 自动刷新** — 检测到 401 时自动用保存的密码重新登录，无需人工干预
- **深度思考** — 支持 reasoning\_content 字段分离输出
- **Vision 图像理解** — 支持图片上传、fork 后 vision 模型对话
- **文本文件上传** — 支持 .txt/.md/.py 等文本文件直接上传（走 ref\_file\_ids）
- **联网搜索** — 支持 search 模型变体的 `search_enabled` 参数
- **上游 HTTP 代理** — 管理面板一键配置 `127.0.0.1:端口`（Clash/v2rayN 等）
- **管理面板** — 内嵌单文件 Web UI，支持手机号/邮箱登录、cURL 导入、用量统计
- **纯 HTTP 方案** — 不依赖浏览器/Playwright/Chrome，curl\_cffi 模拟 Chrome TLS 指纹
- **会话管理** — Token 超限自动续接（session\_store.py）
- **用量统计** — 按模型/时间维度聚合 Token 用量（usage\_store.py）

## 架构

```
┌──────────────────────────────────────────────────────────┐
│               OpenAI / Anthropic 兼容客户端                 │
│      (ChatBox / LobeChat / Cherry Studio / Cline)         │
└───────────────┬──────────────────────────────────────────┘
                │  /v1/chat/completions  /v1/messages
                ▼
┌──────────────────────────────────────────────────────────┐
│                 DeepSeek Free API Proxy (FastAPI)           │
│  ┌─────────┐  ┌──────────────┐  ┌──────────────────────┐ │
│  │ 路由层   │  │ Anthropic转换│  │  格式智能检测         │ │
│  │ /v1/*   │──│ anthropic⇄   │──│ detect_format()      │ │
│  │/anthropic│  │ openai互转   │  │ system/stop_sequences │ │
│  └─────────┘  └──────────────┘  └──────────────────────┘ │
│  ┌─────────┐  ┌──────────────┐  ┌──────────────────────┐ │
│  │ 上游代理 │  │  tool_call   │  │  tool_sieve + dsml   │ │
│  │127.0.0.1 │──│ (DSML提示词) │──│ (流式筛分+解析)      │ │
│  └─────────┘  └──────────────┘  └──────────────────────┘ │
│  ┌─────────┐  ┌──────────────┐  ┌──────────────────────┐ │
│  │ 模型发现 │  │   PoW 求解   │  │   Token 自动刷新      │ │
│  │ (动态)   │  │ (Python 纯算法)│  │ (保存密码自动relogin) │ │
│  └─────────┘  └──────────────┘  └──────────────────────┘ │
│  ┌─────────┐  ┌──────────────────────────┐              │
│  │ Vision  │  │ 文件上传/解析             │              │
│  │ 图像理解 │  │ (图片: upload→fork→wait)  │              │
│  └─────────┘  │ (文本: upload→wait)       │              │
│               └──────────────────────────┘              │
└───────────────┬──────────────────────────────────────────┘
                │  HTTPS (curl_cffi, Chrome指纹)
                ▼
┌──────────────────────────────────────────────────────────┐
│        DeepSeek API (chat.deepseek.com)                   │
│  /api/v0/chat/completion (SSE)                            │
│  /api/v0/users/login                                     │
│  /api/v0/chat_session/create                             │
│  /api/v0/chat/create_pow_challenge                       │
│  /api/v0/client/settings?scope=model                     │
│  /api/v0/file/upload_file + fork_file_task               │
└──────────────────────────────────────────────────────────┘
```

## 快速开始

### 手动安装

```bash
# 1. 确保 Python 3.10+
python3 --version

# 2. 安装依赖
pip install fastapi uvicorn curl-cffi python-dotenv tiktoken

# 3. 启动
python3 proxy.py
```

部署完成后访问：**<http://127.0.0.1:8000/admin>**

### 部署脚本（Linux/Termux）

```bash
chmod +x deploy.sh
./deploy.sh           # 前台启动
./deploy.sh --bg      # 后台启动
./deploy.sh --status  # 查看状态
./deploy.sh --stop    # 停止
```

## 配置凭证

打开管理面板 <http://127.0.0.1:8000/admin> 进行配置。

### 方法1：手机号/邮箱登录（推荐）

1. 选择 **手机号** 或 **邮箱** 标签
2. 填入手机号（区号默认 +86）或邮箱
3. 填入密码
4. 点击 **登录**

系统会自动完成：登录获取 Token → 创建聊天 Session → 保存配置到 `token.json`（含密码用于自动刷新）。

### 方法2：cURL 导入

1. 登录 chat.deepseek.com
2. 打开**开发者工具** → **Network** 面板
3. 发送一条消息，找到 `completion` 请求
4. 右键 → **Copy as cURL**
5. 在管理面板展开 **高级: 手动粘贴 cURL**，粘贴 → **保存 cURL**

### 方法3：Cookie 导入

1. 登录 chat.deepseek.com
2. 打开**开发者工具** → **Application** → **Cookies**
3. 导出包含 `userToken` 的 Cookie 字符串
4. 粘贴到管理面板 → 保存

## API 使用

### 1. 列出模型

```bash
curl http://127.0.0.1:8000/v1/models
```

### 2. 非流式对话

```bash
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deepseek-default",
    "messages": [
      {"role": "user", "content": "用Python写一个快速排序"}
    ]
  }'
```

### 3. 流式对话

```bash
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deepseek-reasoner",
    "messages": [
      {"role": "user", "content": "解释量子纠缠"}
    ],
    "stream": true
  }'
```

### 4. Anthropic 兼容对话

使用 `/v1/chat/completions` 并传入 Anthropic 格式请求体（含顶层 `system` 字段），自动识别：

```bash
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "anthropic-version: 2023-06-01" \
  -d '{
    "model": "deepseek-default",
    "system": "用中文回答",
    "messages": [{"role": "user", "content": "解释量子计算"}],
    "max_tokens": 200
  }'
```

返回 Anthropic Messages 格式：

```json
{
  "id": "msg_xxx",
  "type": "message",
  "role": "assistant",
  "content": [{"type": "text", "text": "量子计算是..."}],
  "model": "deepseek-default",
  "stop_reason": "end_turn",
  "usage": {"input_tokens": 15, "output_tokens": 120}
}
```

**流式 Anthropic（SSE 事件完整映射）**：

```bash
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deepseek-reasoner",
    "system": "用中文回答",
    "messages": [{"role": "user", "content": "解释量子纠缠"}],
    "max_tokens": 200,
    "stream": true
  }'
```

**Anthropic 原生路径**（Cherry Studio / Cline 默认）：

```bash
curl http://127.0.0.1:8000/v1/messages          # Anthropic 原生路径
curl http://127.0.0.1:8000/anthropic/v1/messages  # 显式路径
```

**Token 计数**：

```bash
curl http://127.0.0.1:8000/v1/messages/count_tokens \
  -H "Content-Type: application/json" \
  -d '{"messages": [{"role": "user", "content": "Hello world!"}]}'
```

### 5. 文件上传（文本 & 图片）

**文本文件上传**：

```bash
FILE_B64=$(base64 -w0 三体简介.txt)
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deepseek-default",
    "messages": [{
      "role": "user",
      "content": [
        {"type": "text", "text": "这个文件是什么内容？"},
        {"type": "file", "file": {"filename": "三体简介.txt", "file_data": "'"$FILE_B64"'"}}
      ]
    }]
  }'
```

**Vision 图片上传**：

```bash
IMG_B64=$(base64 -w0 photo.png)
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deepseek-vision",
    "messages": [{
      "role": "user",
      "content": [
        {"type": "text", "text": "描述这张图片"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,'"$IMG_B64"'"}}
      ]
    }]
  }'
```

### 6. 工具调用（Function Calling）

```bash
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "deepseek-default",
    "messages": [{"role": "user", "content": "北京今天天气怎么样？"}],
    "tools": [{
      "type": "function",
      "function": {
        "name": "get_weather",
        "description": "查询指定城市的天气",
        "parameters": {
          "type": "object",
          "properties": {"city": {"type": "string", "description": "城市名称"}},
          "required": ["city"]
        }
      }
    }],
    "tool_choice": "auto"
  }'
```

### 7. 模型刷新

```bash
curl -X POST http://127.0.0.1:8000/v1/models/refresh
```

## 模型系统

### 动态模型发现

启动时自动调用 `GET /api/v0/client/settings?scope=model` 获取当前可用模型配置。1小时缓存，支持 `POST /v1/models/refresh` 手动刷新。

### 当前可用模型

模型列表随 DeepSeek 官方动态变化，当前探测到的模型：

| 模型 ID                             | 说明                 |  思考 |  联网 |
| --------------------------------- | ------------------ | :-: | :-: |
| `deepseek-default`                | V4 Flash 基础版       |  ✗  |  ✗  |
| `deepseek-reasoner`               | V4 Flash + 深度思考    |  ✓  |  ✗  |
| `deepseek-search`                 | V4 Flash + 联网搜索    |  ✗  |  ✓  |
| `deepseek-reasoner-search`        | V4 Flash + 思考 + 联网 |  ✓  |  ✓  |
| `deepseek-expert`                 | V4 Pro 基础版         |  ✗  |  ✗  |
| `deepseek-expert-reasoner`        | V4 Pro + 深度思考      |  ✓  |  ✗  |
| `deepseek-expert-search`          | V4 Pro + 联网搜索      |  ✗  |  ✓  |
| `deepseek-expert-reasoner-search` | V4 Pro + 思考 + 联网   |  ✓  |  ✓  |
| `deepseek-vision`                 | Vision 图像理解        |  ✗  |  ✗  |
| `deepseek-vision-reasoner`        | Vision + 深度思考      |  ✓  |  ✗  |

## 工具调用详解

DeepSeek 网页端**不支持**原生 function calling。本代理通过 **DSML XML + CDATA 提示词注入** + **流式筛分** + **DSML 解析**实现。

### 提示词注入

注入 DSML 格式的工具调用指令（`build_dsml_tool_prompt`）：

```xml
<|DSML|tool_calls>
  <|DSML|invoke name="get_weather">
    <|DSML|parameter name="city"><![CDATA[北京]]></|DSML|parameter>
  </|DSML|invoke>
</|DSML|tool_calls>
```

### 流式筛分（`tool_sieve.py`）

有工具调用且 `stream: true` 时，`StreamSieve` 引擎逐字扫描 DeepSeek 响应流，实时分离正文和 DSML 工具调用。筛分未命中时自动 fallback 到全量缓冲解析。

**支持非标准格式：**
- 无空格标签名：`<|DSML|invokename="Bash">`
- 全角竖线：`<｜end▁of▁tool_calls｜>`
- 混合闭合标签：`<｜end▁of▁invoke｜>`

### DSML 解析（`tool_dsml.py`）

字符级扫描引擎：前缀剥离、CDATA 修复、XML 解析、camelCase 适配。

**DSML typo 容错：** DeepSeek 有时生成错误的 DSML 前缀（如 `<|DSDSML|invoke>`、`<|BSML|invoke>`），`strip_dsml_markup` 通过 fallback 搜索已知标记名自动修复。修复前后对比：

```
输入: <|DSDSML|invoke name="Read">
输出: <invoke name="Read">
```

### DeepSeek 原生标记清理

DeepSeek 原生对话标记（`<｜end▁of▁sentence｜>`、`<｜Tool｜>`、`<｜Assistant｜>` 等）会以全角/半角竖线形式泄漏到响应中。代理通过正则表达式在 SSE 流的每个 chunk 上实时清理所有原生标记，支持全角（U+FF5C）和半角（U+007C）竖线。`clean_tool_text()` 函数同时用于非流式响应的 fallback 清理。

### Bash 执行安全补丁

DeepSeek 有时调用 Bash 工具但不提供 `command` 参数。代理在工具调用发出前自动检测并补全：

```python
# DeepSeek 返回空参数 → 代理自动补默认命令
arguments: {} → arguments: {"command": "echo 'ready'"}
```

### 换行保留

`_clean_content()` 函数只清理原生标记，不做任何 `.strip()` 操作，确保 SSE 流式数据中的换行符完整保留。

### DeepSeek 原生对话标记

使用 DeepSeek V3/R1 原生标记（参照 ds2api 的 `MessagesPrepare`）：

```
<｜begin▁of▁sentence｜><｜System｜>系统消息<｜end▁of▁instructions｜><｜User｜>用户消息<｜Assistant｜>
```

## PoW 求解机制

DeepSeek 对 `/api/v0/chat/completion` 端点要求 **Proof of Work (PoW)** 验证。

### 流程

1. 每次请求前调用 `POST /api/v0/chat/create_pow_challenge` 获取 challenge
2. 求解 challenge → 得到 `x-ds-pow-response` header
3. 将 solve 结果附加到聊天请求的 header 中

### 求解器

**纯 Python 实现**（`pow_native.py`），使用 `hashlib.sha3_256`，无需 Node.js 或外部 WASM 文件。DeepSeek 使用自定义算法 `DeepSeekHashV1`，本质是 SHA3-256 哈希碰撞。

## 上游 HTTP 代理

管理面板一键配置上游代理（Clash、v2rayN 等）：

1. 打开 `http://127.0.0.1:8000/admin`
2. 勾选「启用」复选框，输入代理端口
3. 配置自动保存到 `proxy_config.json`，即时生效

```
客户端 → proxy:8000 → 127.0.0.1:PORT → chat.deepseek.com
```

API 操作：

```bash
curl http://127.0.0.1:8000/api/proxy          # 查看配置
curl -X POST http://127.0.0.1:8000/api/proxy \
  -H "Content-Type: application/json" \
  -d '{"enabled": true, "port": 7890}'         # 保存配置
```

## Token 自动刷新

Token 有效期约 **24 小时**。当请求返回 401 时：用保存的密码重新调用 `POST /api/v0/users/login` → 获取新 Token → 创建新 Session → 重试当前请求。

> **前提：** 首次必须通过**账号密码登录**，纯 cURL/Cookie 导入不含密码无法自动刷新。

## 管理命令

```bash
python3 proxy.py                          # 前台运行
PROXY_PORT=9000 python3 proxy.py          # 指定端口

./deploy.sh --bg                          # 后台启动
./deploy.sh --status                      # 查看状态
./deploy.sh --stop                        # 停止

curl -X POST http://127.0.0.1:8000/v1/models/refresh  # 刷新模型列表
curl http://127.0.0.1:8000/health                     # 健康检查
```

**启动后：**

| 地址                             | 说明                   |
| ------------------------------ | -------------------- |
| `http://127.0.0.1:8000/admin`  | Web 管理后台             |
| `http://127.0.0.1:8000/v1`     | OpenAI/Anthropic API |
| `http://127.0.0.1:8000/health` | 健康检查                 |

**完整端点列表：**

| 端点                               | 方法         | 说明                           |
| -------------------------------- | ---------- | ---------------------------- |
| `/v1/chat/completions`           | POST       | OpenAI 兼容（自动检测 Anthropic 格式） |
| `/v1/models`                     | GET        | 列出所有模型                       |
| `/v1/models/{id}`                | GET        | 模型详情                         |
| `/v1/models/refresh`             | POST       | 强制刷新模型列表                     |
| `/v1/messages`                   | POST       | Anthropic 原生聊天               |
| `/v1/messages/count_tokens`      | POST       | Anthropic Token 计数           |
| `/anthropic/v1/chat/completions` | POST       | 显式 Anthropic 聊天              |
| `/anthropic/v1/messages`         | POST       | 显式 Anthropic 原生              |
| `/api/proxy`                     | GET/POST   | 上游代理配置                       |
| `/api/usage`                     | GET/DELETE | 用量统计                         |
| `/api/config`                    | GET/POST   | 凭证配置                         |
| `/api/login`                     | POST       | 手机号/邮箱登录                     |
| `/health`                        | GET        | 健康检查                         |

## 项目结构

```
ds-free-api/
├── proxy.py              # 主程序（~2200行）
├── anthropic_convert.py  # Anthropic↔OpenAI 格式转换（~582行）
├── tool_call.py          # 工具调用：DSML 提示词构建、解析入口（~267行）
├── tool_dsml.py          # DSML 解析器（~435行）
├── tool_sieve.py         # 流式筛分引擎（~170行）
├── pow_native.py         # PoW 求解器：纯 Python SHA3-256（~124行）
├── session_store.py      # 会话管理（~95行）
├── usage_store.py        # 用量统计（~129行）
├── deploy.sh             # 一键部署脚本
├── requirements.txt      # Python 依赖
├── token.example.json    # 配置文件模板
├── token.json            # 实际配置（.gitignore）
└── proxy_config.json     # 上游代理配置
```

## 配置参考

### token.json

```json
{
  "token": "eyJ...",
  "session_id": "abc-def-123...",
  "headers": {
    "authorization": "Bearer YOUR_TOKEN",
    "x-client-version": "2.0.2",
    "x-client-platform": "web"
  },
  "account": "+86 138xxxx",
  "login_type": "phone",
  "_password": "your_password",
  "_mobile": "138xxxx",
  "_area_code": "+86"
}
```

### proxy\_config.json

```json
{
  "enabled": false,
  "port": 7890
}
```

**环境变量：** `PROXY_PORT` — 监听端口（默认 `8000`）

## 依赖

```bash
pip install fastapi uvicorn curl-cffi python-dotenv tiktoken
```

| 依赖              | 用途                         |
| --------------- | -------------------------- |
| `fastapi`       | Web 框架                     |
| `uvicorn`       | ASGI 服务器                   |
| `curl-cffi`     | HTTP 客户端（模拟 Chrome TLS 指纹） |
| `python-dotenv` | 环境变量加载                     |
| `tiktoken`      | Token 计数                   |

- Python 3.10+ — 运行环境
- **无需 Node.js** — PoW 求解器已改为纯 Python

## 限制与已知问题

| 限制                   | 说明                                  |
| -------------------- | ----------------------------------- |
| Token 有效期            | 约 24 小时过期，需要密码登录来自动刷新               |
| 并发限制                 | 免费版每账号限制约 2 并发请求                    |
| 仅 Chat Completions   | 不支持 Embeddings、Fine-tuning          |
| PoW 耗时               | 每次请求先获取 challenge 并求解（Python 纯算法较慢） |
| 非流式走 SSE             | DeepSeek 只提供 SSE，非流式请求缓冲后合并返回       |
| 非原生 Function Calling | 通过文本提示模拟                            |
| ~~Claude Code 不兼容~~  | 已修复 — 支持 Anthropic 原生格式，含工具调用解析容错 |
| DSML typo 容错          | DeepSeek 可能生成 `<|DSDSML|invoke>`、`<|BSML|invoke>` 等错误前缀，代理自动修复 |
| Bash 参数缺失           | DeepSeek 有时漏传工具必需参数（如 Bash 的 command），代理自动补默认值 |

## 常见问题

**Q: 启动后访问 /admin 显示空白？**
A: 管理面板是内嵌 HTML，检查浏览器 Console（F12）是否有 JS 报错。

**Q: PoW 求解失败？**
A: 当前使用纯 Python SHA3-256 求解，确保 Python 版本 ≥ 3.10。

**Q: Token 过期后怎么办？**
A: 使用**账号密码登录**的代理会自动刷新。cURL/Cookie 导入需手动重新导入。

**Q: 指定 expert 模型但被降级到 default？**
A: Token 或 Session 过期导致，在管理面板重新登录即可。

**Q: 可以部署到公网？**
A: 建议 Nginx 反向代理 + HTTPS + IP 白名单。API Key 不校验。

## 许可与致谢

MIT License

**参考项目：**

- [NIyueeE/ds-free-api](https://github.com/NIyueeE/ds-free-api) — Rust 原版，DeepSeek API 逆向思路和 PoW 算法参考
- [CJackHwang/ds2api](https://github.com/CJackHwang/ds2api) — DSML 工具调用格式、流式筛分架构、DeepSeek 原生对话标记
- [GoblinHonest/mimo2api\_mimoapi](https://github.com/GoblinHonest/mimo2api_mimoapi) — 会话管理设计参考
- [xstjmark21-cmyk](https://github.com/xstjmark21-cmyk) — Vision 功能模型 Token 算力支持

