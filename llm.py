"""Chat Completions client with token and latency accounting.

Only the endpoint, a model id and an API key are accepted. No credential is
written to disk, logged or embedded into a report; the caller decides where
input text goes. Every call returns usage numbers so a run can be costed.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
import time
from typing import Callable
from urllib import error, request

from checker import CheckError, completion_url

MAX_RESPONSE_BYTES = 2_000_000


@dataclass
class LLMResult:
    """One model answer plus the accounting needed to price a run."""

    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    elapsed: float = 0.0
    rounds: int = 1

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class _NoRedirect(request.HTTPRedirectHandler):
    """A redirected request could leak the key to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise CheckError("模型服务发生重定向。请填写最终 API 地址后重试。")


def strip_code_fence(text: str) -> str:
    cleaned = text.strip()
    fenced = re.fullmatch(r"```(?:json|JSON)?\s*(.*?)\s*```", cleaned, re.S)
    return fenced.group(1) if fenced else cleaned


class LLMClient:
    """Serialises chat-completions calls and keeps the transport injectable."""

    def __init__(self, base_url: str, api_key: str, model: str, json_mode: bool = True,
                 timeout: int = 90, transport: Callable | None = None):
        self.endpoint = completion_url(base_url)
        if not model.strip():
            raise CheckError("请在侧栏填写模型名称。")
        self.api_key = (api_key or "").strip()
        self.model = model.strip()
        self.json_mode = json_mode
        self.timeout = timeout
        self.transport = transport
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.calls = 0

    def _post(self, body: dict) -> dict:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        req = request.Request(self.endpoint, data=json.dumps(body).encode(), headers=headers, method="POST")
        opener = self.transport or request.build_opener(_NoRedirect()).open
        try:
            with opener(req, timeout=self.timeout) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except error.HTTPError as exc:
            hints = {400: "请检查模型名称；如不支持 JSON 模式，可关闭侧栏的 JSON 输出选项。",
                     401: "请检查 API Key。", 403: "请检查服务权限。", 404: "请检查 API 地址和模型名称。",
                     429: "请检查额度或稍后重试。", 500: "模型服务内部错误，请稍后重试。",
                     502: "模型服务网关错误，请稍后重试。", 503: "模型服务繁忙，请稍后重试。"}
            raise CheckError(f"模型服务返回 HTTP {exc.code}。" + hints.get(exc.code, "请稍后重试。")) from None
        except (error.URLError, TimeoutError, OSError):
            raise CheckError("模型服务连接失败或超时，请检查 API 地址和网络后重试。") from None
        if len(raw) > MAX_RESPONSE_BYTES:
            raise CheckError("模型响应过大，请缩小输入范围。")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            raise CheckError("模型服务返回的不是 JSON，请检查 API 地址。") from None
        if not isinstance(data, dict):
            raise CheckError("模型服务返回的响应结构不正确，请检查兼容接口设置。")
        return data

    def complete_json(self, system: str, user: str, max_tokens: int = 3000) -> LLMResult:
        body = {"model": self.model, "messages": [{"role": "system", "content": system},
                                                  {"role": "user", "content": user}],
                "stream": False, "max_tokens": max_tokens}
        if self.json_mode:
            body["response_format"] = {"type": "json_object"}
        started = time.perf_counter()
        data = self._post(body)
        elapsed = time.perf_counter() - started
        self.calls += 1
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise CheckError("模型服务未返回 choices 数组，请检查兼容接口设置。")
        choice = choices[0]
        if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
            raise CheckError("模型服务返回的响应结构不正确，请检查兼容接口设置。")
        if choice.get("finish_reason") == "length":
            raise CheckError("模型输出达到长度上限，请缩小稿件范围后重试。")
        text = choice["message"].get("content")
        if not isinstance(text, str) or not text.strip():
            raise CheckError("模型未返回文本结果，请检查模型设置。")
        usage = data.get("usage") or {}
        if not isinstance(usage, dict):
            raise CheckError("模型服务的 usage 格式不正确。")
        try:
            prompt_tokens = max(0, int(usage.get("prompt_tokens") or 0))
            completion_tokens = max(0, int(usage.get("completion_tokens") or 0))
        except (TypeError, ValueError):
            raise CheckError("模型服务的词元用量不是有效数字。") from None
        self.prompt_tokens += prompt_tokens
        self.completion_tokens += completion_tokens
        try:
            parsed = json.loads(strip_code_fence(text))
        except json.JSONDecodeError:
            raise CheckError("模型返回内容不符合预期 JSON 格式，请重试或检查兼容接口设置。") from None
        if not isinstance(parsed, dict):
            raise CheckError("模型返回的 JSON 顶层不是对象，请检查提示词与模型设置。")
        return LLMResult(text=json.dumps(parsed, ensure_ascii=False), prompt_tokens=prompt_tokens,
                         completion_tokens=completion_tokens, elapsed=elapsed)

    def usage(self) -> dict:
        return {"calls": self.calls, "prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens,
                "total_tokens": self.prompt_tokens + self.completion_tokens}
