"""
API 客户端
=========

基于 OpenAI Chat Completions 兼容协议（DeepSeek、MiniMax、Moonshot、
智谱、Ollama、OneAPI 等均支持），流式（SSE）输出。

为了零外部依赖，全部使用 Python 标准库：urllib + json + ssl。
"""
from __future__ import annotations

import json
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from .config import ProviderConfig


@dataclass
class ChatMessage:
    role: str            # "system" | "user" | "assistant"
    content: str


class APIError(Exception):
    """API 调用错误，message 中含可读的错误信息。"""


# 进度回调签名: (delta_text: str, full_text: str) -> None
# 错误回调签名: (error_message: str) -> None
# 完成回调签名: (full_text: str, usage: dict|None) -> None
ProgressCB = Callable[[str, str], None]
ErrorCB = Callable[[str], None]
DoneCB = Callable[[str, Optional[dict]], None]


def _build_ssl_context() -> ssl.SSLContext:
    """构造 SSL 上下文。macOS 上使用系统证书。"""
    ctx = ssl.create_default_context()
    # macOS 某些 Python 构建下，certifi 不在，使用系统证书链
    return ctx


def _http_post_stream(
    url: str,
    headers: Dict[str, str],
    body: dict,
    ssl_ctx: ssl.SSLContext,
    timeout: float = 60.0,
) -> urllib.request.addinfourl:
    """发起流式 POST，返回 response 对象（未读取 body）。"""
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers=headers,
        method="POST",
    )
    return urllib.request.urlopen(req, timeout=timeout, context=ssl_ctx)


def stream_chat(
    provider: ProviderConfig,
    messages: List[ChatMessage],
    *,
    temperature: float = 0.7,
    max_tokens: int = 2048,
    on_progress: Optional[ProgressCB] = None,
    on_error: Optional[ErrorCB] = None,
    on_done: Optional[DoneCB] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> str:
    """
    流式调用一个 OpenAI 兼容 Chat Completions 接口。

    - on_progress(delta, full) 每收到一个增量片段就触发
    - on_error(msg) 任意时刻出错触发（之后函数返回）
    - on_done(full, usage) 正常完成触发
    - cancel_check() 返回 True 时停止读取并返回当前累积的 full

    返回最终累积的完整文本（出错时也返回已收到的内容）。
    """
    if not provider.api_key:
        msg = f"[{provider.name}] 缺少 API Key，请先在「设置」里填写。"
        if on_error:
            on_error(msg)
        raise APIError(msg)

    base = provider.base_url.rstrip("/")
    # 大多数兼容协议都使用 /chat/completions；Ollama 是 /api/chat
    if base.endswith("/api/chat") or base.endswith("/api/generate"):
        url = base
    else:
        url = f"{base}/chat/completions"

    payload = {
        "model": provider.model,
        "messages": [{"role": m.role, "content": m.content} for m in messages],
        "temperature": float(temperature),
        "max_tokens": int(max_tokens),
        "stream": True,
    }

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {provider.api_key}",
        "Accept": "text/event-stream",
    }

    full_text = ""
    usage: Optional[dict] = None
    response = None
    try:
        ssl_ctx = _build_ssl_context()
        response = _http_post_stream(url, headers, payload, ssl_ctx, timeout=60.0)
        # 按行读取 SSE 流
        for raw_line in response:
            if cancel_check and cancel_check():
                break
            try:
                line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
            except Exception:
                continue
            if not line:
                continue
            # SSE: "data: {...}" 或 "data: [DONE]"
            if line.startswith("data:"):
                data_str = line[5:].lstrip()
                if data_str == "[DONE]":
                    break
                try:
                    obj = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                # 兼容两种结构：choices[].delta.content  或  choices[].text
                try:
                    choice = obj["choices"][0]
                    delta = (
                        choice.get("delta", {}).get("content")
                        or choice.get("text")
                        or ""
                    )
                except (KeyError, IndexError, TypeError):
                    delta = ""
                if delta:
                    full_text += delta
                    if on_progress:
                        try:
                            on_progress(delta, full_text)
                        except Exception:
                            pass
                # usage（部分服务在最后一个 chunk 附带）
                if "usage" in obj and obj["usage"]:
                    usage = obj["usage"]

    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="replace")[:500]
        except Exception:
            pass
        msg = f"[{provider.name}] HTTP {e.code} {e.reason}\n{err_body}"
        if on_error:
            on_error(msg)
        raise APIError(msg) from e
    except urllib.error.URLError as e:
        msg = f"[{provider.name}] 网络错误：{e.reason}"
        if on_error:
            on_error(msg)
        raise APIError(msg) from e
    except APIError:
        raise
    except Exception as e:  # noqa: BLE001
        msg = f"[{provider.name}] 异常：{type(e).__name__}: {e}"
        if on_error:
            on_error(msg)
        raise APIError(msg) from e
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass

    if on_done:
        try:
            on_done(full_text, usage)
        except Exception:
            pass
    return full_text


def test_connection(provider: ProviderConfig, timeout: float = 15.0) -> str:
    """
    非流式探活：发一条最简短的请求，返回 "OK" 或错误信息。
    用于在 GUI 里「测试连接」按钮。
    """
    if not provider.api_key:
        return "缺少 API Key"
    base = provider.base_url.rstrip("/")
    url = base if base.endswith("/api/chat") else f"{base}/chat/completions"

    payload = {
        "model": provider.model,
        "messages": [{"role": "user", "content": "ping"}],
        "stream": False,
        "max_tokens": 1,
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {provider.api_key}",
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")

    start = time.time()
    try:
        ssl_ctx = _build_ssl_context()
        with urllib.request.urlopen(req, timeout=timeout, context=ssl_ctx) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            elapsed = time.time() - start
            return f"OK ({elapsed:.2f}s)"
    except urllib.error.HTTPError as e:
        try:
            err = e.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            err = ""
        return f"HTTP {e.code} {e.reason}\n{err}"
    except urllib.error.URLError as e:
        return f"网络错误：{e.reason}"
    except Exception as e:  # noqa: BLE001
        return f"异常：{type(e).__name__}: {e}"
