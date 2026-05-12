"""
Anthropic API ↔ OpenAI API 格式互转模块

支持：
- Anthropic /v1/messages 请求 → OpenAI /v1/chat/completions 请求（含 tools/messages/thinking）
- OpenAI 响应 → Anthropic Messages 响应（流式 SSE & 非流式 JSON）
- 完整的 tool_use/tool_result 消息闭环
- 智能格式检测
"""

import json
import re
import time
import uuid

_TCALL_RE = re.compile(r'<tool_call>\s*(.*?)\s*</tool_call>', re.DOTALL)
_DSML_RE = re.compile(r'<\|DSML\|tool_calls>(.*?)</\|DSML\|tool_calls>', re.DOTALL)
_DSML_INVOKE_RE = re.compile(r'<\|DSML\|invoke\s+name="([^"]+)"(?:\s*>|\s+)(.*?)</\|DSML\|invoke>', re.DOTALL)
_DSML_PARAM_RE = re.compile(r'<\|DSML\|parameter\s+name="([^"]+)"(?:\s*>|\s+)<!\[CDATA\[(.*?)\]\]></\|DSML\|parameter>', re.DOTALL)
_DSML_BARE_INVOKE_RE = re.compile(r'<invoke\s+name=[\'"]([^\'"]+)[\'"]>(.*?)</invoke>', re.DOTALL | re.IGNORECASE)


def detect_format(body: dict) -> str:
    if "system" in body and isinstance(body.get("system"), (str, list)):
        return "anthropic"
    if "stop_sequences" in body:
        return "anthropic"
    if "tools" in body and isinstance(body["tools"], list) and body["tools"]:
        t = body["tools"][0]
        if isinstance(t, dict) and "input_schema" in t:
            return "anthropic"
    messages = body.get("messages", [])
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, list):
            return "anthropic"
    return "openai"


def parse_tool_call_xml(text: str) -> list[dict]:
    """从文本中提取 Claude Code <tool_call> XML 块。
    返回 [{id, name, input}, ...]"""
    results = []
    for match in _TCALL_RE.finditer(text if text else ""):
        inner = match.group(1).strip()
        try:
            obj = _parse_json_leniently(inner)
            if isinstance(obj, dict):
                func_name = obj.get("function", "")
                params = obj.get("params", obj.get("arguments", "{}"))
                if isinstance(params, str):
                    try:
                        params = _parse_json_leniently(params)
                    except (json.JSONDecodeError, ValueError):
                        pass
                results.append({
                    "id": f"toolu_{uuid.uuid4().hex[:12]}",
                    "name": str(func_name),
                    "input": params if isinstance(params, dict) else {},
                })
                continue
        except (json.JSONDecodeError, ValueError):
            pass
        func_match = re.search(r'function[=:]\s*["\']?(\w+)', inner)
        name = func_match.group(1) if func_match else ""
        params = {}
        for pm in re.finditer(r'(\w+)\s*[=:]\s*(.+?)(?:\n|$)', inner):
            val = pm.group(2).strip().strip('"').strip("'")
            params[pm.group(1)] = val
        if name:
            results.append({
                "id": f"toolu_{uuid.uuid4().hex[:12]}",
                "name": name,
                "input": params if params else {"_raw": inner[:200]},
            })
    return results


def strip_tool_call_xml(text: str) -> str:
    """移除文本中的 <tool_call> XML 块"""
    if not text:
        return ""
    return _TCALL_RE.sub("", text).strip()


def parse_dsml_from_text(text: str) -> tuple[list[dict], str]:
    tools = []
    clean = text if text else ""
    norm = text.replace("<|DSML|", "").replace("|DSML|", "").replace("<|DSML", "<").replace("DSML|", "") if text else ""
    for pattern, is_invoke in [(_DSML_RE, False), (_DSML_BARE_INVOKE_RE, True)]:
        if is_invoke:
            for m in pattern.finditer(norm):
                name = m.group(1).strip()
                inner = m.group(2)
                args = {}
                for pm in _DSML_PARAM_RE.finditer(inner):
                    args[pm.group(1)] = pm.group(2)
                if name:
                    tools.append({
                        "id": f"toolu_{uuid.uuid4().hex[:12]}",
                        "name": name,
                        "input": args if args else {"_raw": inner.strip()[:200]},
                    })
        else:
            for m in pattern.finditer(norm if is_invoke else (text or "")):
                inner = m.group(1)
                if is_invoke:
                    name_match = re.search(r'invoke\s+name="([^"]+)"', inner)
                    if name_match:
                        for im in _DSML_INVOKE_RE.finditer(text):
                            name = im.group(1).strip()
                            args_body = im.group(2)
                            args = {}
                            for pm in _DSML_PARAM_RE.finditer(args_body):
                                args[pm.group(1)] = pm.group(2)
                            tools.append({
                                "id": f"toolu_{uuid.uuid4().hex[:12]}",
                                "name": name,
                                "input": args if args else {},
                            })
                else:
                    for im in _DSML_INVOKE_RE.finditer(inner):
                        name = im.group(1).strip()
                        args_body = im.group(2)
                        args = {}
                        for pm in _DSML_PARAM_RE.finditer(args_body):
                            args[pm.group(1)] = pm.group(2)
                        tools.append({
                            "id": f"toolu_{uuid.uuid4().hex[:12]}",
                            "name": name,
                            "input": args if args else {},
                        })
    if tools:
        clean = re.sub(r'<\|DSML\|tool_calls>.*?</\|DSML\|tool_calls>', '', text, flags=re.DOTALL) if text else ""
        clean = re.sub(r'<\|DSML\|.*?\|DSML\|>', '', clean)
        clean = re.sub(r'<\|DSML\|.*?>', '', clean)
        clean = re.sub(r'</\|DSML\|.*?>', '', clean)
        clean = clean.strip()
    return tools, clean


def _parse_json_leniently(s: str):
    """宽松 JSON 解析，容忍末尾多余逗号"""
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        s = s.strip()
        if s.endswith(","):
            return json.loads(s[:-1])
        raise

def anthropic_to_openai(anthropic_body: dict) -> dict:
    openai_body = {}

    openai_body["model"] = anthropic_body.get("model", "deepseek-default")

    if "max_tokens" in anthropic_body:
        openai_body["max_tokens"] = anthropic_body["max_tokens"]

    openai_body["stream"] = anthropic_body.get("stream", False)

    if "temperature" in anthropic_body:
        openai_body["temperature"] = anthropic_body["temperature"]

    if "top_p" in anthropic_body:
        openai_body["top_p"] = anthropic_body["top_p"]

    top_k = anthropic_body.get("top_k")
    if top_k is not None:
        openai_body["top_k"] = top_k

    stop_seqs = anthropic_body.get("stop_sequences")
    if stop_seqs:
        openai_body["stop"] = stop_seqs

    thinking = anthropic_body.get("thinking")
    if isinstance(thinking, dict):
        budget = thinking.get("budget_tokens")
        if budget is not None:
            openai_body["thinking_budget_tokens"] = budget

    tools = anthropic_body.get("tools")
    if tools:
        openai_body["tools"] = _convert_anthropic_tools(tools)

    tool_choice = anthropic_body.get("tool_choice")
    if tool_choice:
        openai_body["tool_choice"] = _convert_anthropic_tool_choice(tool_choice)

    metadata = anthropic_body.get("metadata")
    if metadata:
        openai_body["metadata"] = metadata

    messages = anthropic_body.get("messages", [])

    system_text = anthropic_body.get("system")
    if isinstance(system_text, str):
        messages = [{"role": "system", "content": system_text}] + list(messages)
    elif isinstance(system_text, list):
        system_content = _concat_text_blocks(system_text)
        messages = [{"role": "system", "content": system_content}] + list(messages)

    openai_messages = _convert_messages_anthropic_to_openai(messages)

    openai_body["messages"] = openai_messages

    return openai_body


def _convert_anthropic_tools(anthropic_tools: list) -> list:
    openai_tools = []
    for tool in anthropic_tools:
        name = tool.get("name", "")
        desc = tool.get("description", "")
        schema = tool.get("input_schema", {"type": "object", "properties": {}})
        openai_tools.append({
            "type": "function",
            "function": {
                "name": name,
                "description": desc,
                "parameters": schema,
            },
        })
    return openai_tools


def _convert_anthropic_tool_choice(tool_choice) -> str | dict:
    if isinstance(tool_choice, dict):
        tc_type = tool_choice.get("type", "")
        if tc_type == "auto":
            return "auto"
        if tc_type == "any":
            return "required"
        if tc_type == "tool":
            name = tool_choice.get("name", "")
            if name:
                return {"type": "function", "function": {"name": name}}
        return "auto"
    if isinstance(tool_choice, str):
        if tool_choice == "auto":
            return "auto"
        if tool_choice == "any":
            return "required"
    return "auto"


def _convert_messages_anthropic_to_openai(messages: list) -> list:
    openai_messages = []
    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")

        if isinstance(content, list):
            text_parts, tool_calls, tool_results = _split_anthropic_blocks(content)

            if role == "assistant" and tool_calls:
                oai_msg = {"role": "assistant", "content": None}
                if text_parts:
                    oai_msg["content"] = text_parts
                oai_msg["tool_calls"] = tool_calls
                openai_messages.append(oai_msg)
            elif role == "user" and tool_results:
                for tr in tool_results:
                    openai_messages.append({
                        "role": "tool",
                        "tool_call_id": tr["tool_use_id"],
                        "content": tr["content"],
                    })
                if text_parts:
                    openai_messages.append({"role": "user", "content": text_parts})
            else:
                oai_content = text_parts if text_parts else ""
                if not isinstance(content, str):
                    image_parts = []
                    for block in content:
                        if isinstance(block, dict) and block.get("type") == "image":
                            source = block.get("source", {})
                            if source.get("type") == "base64":
                                mt = source.get("media_type", "image/png")
                                data = source.get("data", "")
                                image_parts.append({
                                    "type": "image_url",
                                    "image_url": {"url": f"data:{mt};base64,{data}"},
                                })
                            elif source.get("type") == "url":
                                image_parts.append({
                                    "type": "image_url",
                                    "image_url": {"url": source.get("url", "")},
                                })
                    if image_parts:
                        parts = []
                        if text_parts:
                            parts.append({"type": "text", "text": text_parts})
                        parts.extend(image_parts)
                        oai_content = parts
                openai_messages.append({"role": role, "content": oai_content})
        else:
            tcx_tools = parse_tool_call_xml(content) if isinstance(content, str) else []
            if tcx_tools and role == "assistant":
                oai_tool_calls = []
                for tc in tcx_tools:
                    oai_tool_calls.append({
                        "id": tc["id"],
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": json.dumps(tc["input"], ensure_ascii=False),
                        },
                    })
                clean = strip_tool_call_xml(content)
                openai_messages.append({"role": "assistant", "content": clean or None, "tool_calls": oai_tool_calls})
            else:
                clean = strip_tool_call_xml(content) if isinstance(content, str) else content
                openai_messages.append({"role": role, "content": clean})

    return openai_messages


def _split_anthropic_blocks(blocks: list) -> tuple:
    text_parts = ""
    tool_calls = []
    tool_results = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        btype = block.get("type", "")
        if btype == "text":
            text_parts += block.get("text", "")
        elif btype == "tool_use":
            tool_input = block.get("input", {})
            tool_calls.append({
                "id": block.get("id", ""),
                "type": "function",
                "function": {
                    "name": block.get("name", ""),
                    "arguments": json.dumps(tool_input, ensure_ascii=False),
                },
            })
        elif btype == "tool_result":
            content = block.get("content", "")
            if isinstance(content, list):
                content = _concat_text_blocks(content)
            tool_results.append({
                "tool_use_id": block.get("tool_use_id", ""),
                "content": content if content else "",
            })
    return text_parts, tool_calls, tool_results


def _concat_text_blocks(blocks: list) -> str:
    parts = []
    for block in blocks:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
    return "".join(parts)


def openai_chunk_to_anthropic_sse(
    openai_chunk: dict,
    message_id: str,
    model: str,
    *,
    _state: dict | None = None,
) -> list[str]:
    if _state is None:
        _state = {}

    events = []
    choices = openai_chunk.get("choices", [])
    if not choices:
        return events

    choice = choices[0]
    delta = choice.get("delta", {})
    finish_reason = choice.get("finish_reason")

    tool_calls = delta.get("tool_calls")

    if delta.get("role") and not _state.get("started") and not tool_calls:
        return events

    if not _state.get("started"):
        _state["started"] = True
        _state["content_block_index"] = 0
        events.append(_sse("message_start", {
            "type": "message_start",
            "message": {
                "id": message_id,
                "type": "message",
                "role": "assistant",
                "content": [],
                "model": model,
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {"input_tokens": 0, "output_tokens": 0},
            },
        }))

    is_tool = bool(tool_calls)
    if finish_reason == "tool_calls":
        tc_idx = _state.get("_current_tool_index", 0)
        for i in range(tc_idx + 1):
            if _state.get(f"tool_{i}"):
                events.append(_sse("content_block_stop", {
                    "type": "content_block_stop",
                    "index": i,
                }))
        events.append(_sse("message_delta", {
            "type": "message_delta",
            "delta": {"stop_reason": "tool_use", "stop_sequence": None},
            "usage": {"output_tokens": 0},
        }))
        events.append(_sse("message_stop", {
            "type": "message_stop",
        }))
        return events

    if is_tool:
        for tc_info in tool_calls:
            tc_index = tc_info.get("index", 0)
            tc_id = tc_info.get("id")
            tc_func = tc_info.get("function", {})
            tc_name = tc_func.get("name", "")
            tc_args = tc_func.get("arguments", "")
            state_key = f"tool_{tc_index}"

            if (tc_id or tc_name) and not _state.get(state_key):
                _state[state_key] = True
                _state["_current_tool_index"] = tc_index
                events.append(_sse("content_block_start", {
                    "type": "content_block_start",
                    "index": tc_index,
                    "content_block": {
                        "type": "tool_use",
                        "id": tc_id or "",
                        "name": tc_name,
                        "input": {},
                    },
                }))
            elif tc_id and _state.get(state_key):
                pass

            if tc_args:
                events.append(_sse("content_block_delta", {
                    "type": "content_block_delta",
                    "index": tc_index,
                    "delta": {
                        "type": "input_json_delta",
                        "partial_json": tc_args,
                    },
                }))

        return events

    content_text = delta.get("content") or ""
    thinking_text = delta.get("reasoning_content") or ""

    if (content_text or thinking_text) and not _state.get("text_block_started"):
        _state["text_block_started"] = True
        block_type = "thinking" if thinking_text else "text"
        events.append(_sse("content_block_start", {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": block_type, "text": ""},
        }))

    if content_text:
        events.append(_sse("content_block_delta", {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "text_delta", "text": content_text},
        }))
    if thinking_text:
        events.append(_sse("content_block_delta", {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "thinking_delta", "thinking": thinking_text},
        }))

    if finish_reason:
        if _state.get("text_block_started"):
            events.append(_sse("content_block_stop", {
                "type": "content_block_stop",
                "index": 0,
            }))
        stop_reason = _map_finish_reason(finish_reason)
        events.append(_sse("message_delta", {
            "type": "message_delta",
            "delta": {"stop_reason": stop_reason, "stop_sequence": None},
            "usage": {"output_tokens": 0},
        }))
        events.append(_sse("message_stop", {
            "type": "message_stop",
        }))

    return events


def openai_response_to_anthropic(openai_body: dict, *, model: str = "") -> dict:
    msg_id = f"msg_{uuid.uuid4().hex[:24]}"
    choices = openai_body.get("choices", [])
    choice = choices[0] if choices else {}
    message = choice.get("message", {})
    finish_reason = choice.get("finish_reason", "stop")
    usage = openai_body.get("usage", {})

    content_blocks = []

    if message.get("reasoning_content"):
        content_blocks.append({
            "type": "thinking",
            "thinking": message["reasoning_content"],
        })

    if message.get("content"):
        clean_text = strip_tool_call_xml(message["content"])
        dsml_tools, dsml_clean = parse_dsml_from_text(clean_text)
        if dsml_tools:
            if dsml_clean:
                content_blocks.append({"type": "text", "text": dsml_clean})
            for tc in dsml_tools:
                content_blocks.append(tc)
        elif clean_text:
            content_blocks.append({"type": "text", "text": clean_text})
        tcx_tools = parse_tool_call_xml(message["content"])
        for tc in tcx_tools:
            content_blocks.append({
                "type": "tool_use",
                "id": tc["id"],
                "name": tc["name"],
                "input": tc["input"],
            })

    if message.get("tool_calls"):
        for tc in message["tool_calls"]:
            try:
                tc_input = json.loads(tc.get("function", {}).get("arguments", "{}"))
            except (json.JSONDecodeError, TypeError):
                tc_input = {}
            content_blocks.append({
                "type": "tool_use",
                "id": tc.get("id", ""),
                "name": tc.get("function", {}).get("name", ""),
                "input": tc_input,
            })

    stop_reason = _map_finish_reason(finish_reason)

    return {
        "id": msg_id,
        "type": "message",
        "role": "assistant",
        "content": content_blocks,
        "model": model or openai_body.get("model", ""),
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": usage.get("prompt_tokens", 0),
            "output_tokens": usage.get("completion_tokens", 0),
        },
    }


def anthropic_error_response(message: str, error_type: str = "invalid_request_error") -> dict:
    return {
        "type": "error",
        "error": {"type": error_type, "message": message},
    }


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}"


def _map_finish_reason(reason: str | None) -> str:
    if reason in ("stop", None):
        return "end_turn"
    if reason == "length":
        return "max_tokens"
    if reason == "tool_calls":
        return "tool_use"
    return "end_turn"
