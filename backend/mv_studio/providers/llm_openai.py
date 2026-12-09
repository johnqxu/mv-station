"""OpenAI-compatible LLM/VLM provider targeting local omlx/Qwen4 or MTPLX endpoints."""

import asyncio
import base64
import json
import logging
import mimetypes
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)
logger = logging.getLogger(__name__)

THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)
TRANSIENT_HTTP_STATUS_CODES = frozenset({409, 503, 507})


def _extract_http_error_detail(resp: httpx.Response) -> str:
    try:
        payload = resp.json()
        if isinstance(payload, dict):
            if isinstance(payload.get("detail"), str) and payload["detail"].strip():
                return payload["detail"].strip()[:240]
            err = payload.get("error")
            if isinstance(err, dict) and isinstance(err.get("message"), str) and err["message"].strip():
                return err["message"].strip()[:240]
    except Exception:
        pass
    text = (resp.text or "").strip()
    return text[:240] if text else f"HTTP {resp.status_code}"


def _strip_reasoning_and_fences(raw: str) -> str:
    cleaned = THINK_BLOCK_RE.sub("", raw).strip()
    if cleaned.startswith("```"):
        cleaned = FENCE_RE.sub("", cleaned).strip()
    # Extract outermost JSON object if extra prose wraps it
    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        cleaned = cleaned[first_brace : last_brace + 1]
    return cleaned


def _encode_image_data_url(path_str: str) -> str:
    p = Path(path_str)
    try:
        if p.is_file() and p.stat().st_size > 350_000:
            ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                for cand in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/usr/bin/ffmpeg"):
                    if Path(cand).is_file():
                        ffmpeg = cand
                        break
            if ffmpeg:
                proc = subprocess.run(
                    [
                        ffmpeg,
                        "-v",
                        "error",
                        "-i",
                        str(p),
                        "-vf",
                        "scale='min(768,iw)':-2",
                        "-q:v",
                        "4",
                        "-f",
                        "image2pipe",
                        "-vcodec",
                        "mjpeg",
                        "pipe:1",
                    ],
                    capture_output=True,
                    timeout=8,
                )
                if proc.returncode == 0 and proc.stdout:
                    b64 = base64.b64encode(proc.stdout).decode("ascii")
                    return f"data:image/jpeg;base64,{b64}"
    except Exception:
        pass

    mime, _ = mimetypes.guess_type(p.name)
    mime = mime or "image/png"
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


class OpenAICompatibleLLMProvider:
    """Async client for local OpenAI-compatible Chat Completions (supports VLM image inputs)."""

    def __init__(
        self,
        base_url: str,
        default_model: str,
        api_key: str = "local",
        timeout_s: float = 180.0,
        transient_retry_delays: tuple[float, ...] = (2.5, 5.0),
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.default_model = default_model
        self.api_key = api_key
        self.timeout_s = timeout_s
        self.transient_retry_delays = transient_retry_delays

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        images: list[str] | None = None,
        model: str | None = None,
        history: list[dict[str, str]] | None = None,
        temperature: float | None = None,
        seed: int | None = None,
        enable_thinking: bool = False,
        reasoning_effort: str | None = None,
        max_tokens: int = 8192,
    ) -> T:
        target_model = model or self.default_model
        if images:
            user_content: Any = [{"type": "text", "text": user_prompt}]
            for img_path in images:
                user_content.append(
                    {"type": "image_url", "image_url": {"url": _encode_image_data_url(img_path)}}
                )
        else:
            user_content = user_prompt

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
        ]
        if history:
            for item in history:
                role = item.get("role")
                content = item.get("content")
                if role in ("user", "assistant") and content:
                    messages.append({"role": role, "content": content})
        messages.append({"role": "user", "content": user_content})

        last_err: Exception | None = None
        current_max_tokens = max_tokens
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            for attempt in range(2):
                effective_temp = (0.35 if attempt == 0 else 0.15) if temperature is None else temperature
                payload: dict[str, Any] = {
                    "model": target_model,
                    "messages": messages,
                    "temperature": effective_temp,
                    "max_tokens": current_max_tokens,
                }
                if seed is not None:
                    payload["seed"] = seed
                if enable_thinking:
                    payload["chat_template_kwargs"] = {"enable_thinking": True}
                effective_effort = "low" if (attempt > 0 and reasoning_effort) else reasoning_effort
                if effective_effort:
                    payload["reasoning_effort"] = effective_effort

                max_transient = len(self.transient_retry_delays)
                resp: httpx.Response | None = None
                for t_idx in range(max_transient + 1):
                    payload["max_tokens"] = current_max_tokens
                    resp = await client.post(
                        f"{self.base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {self.api_key}"},
                        json=payload,
                    )
                    status_code = getattr(resp, "status_code", None)
                    if status_code is None:
                        resp.raise_for_status()
                        break
                    if status_code not in TRANSIENT_HTTP_STATUS_CODES:
                        break
                    detail = _extract_http_error_detail(resp)
                    logger.warning(
                        "LLM transient HTTP %d (attempt %d/%d, max_tokens=%d): %s",
                        status_code,
                        t_idx + 1,
                        max_transient + 1,
                        current_max_tokens,
                        detail,
                    )
                    if t_idx >= max_transient:
                        if status_code == 507:
                            raise RuntimeError(
                                f"本地大模型内存/显存不足 (HTTP 507)：{detail}。请确认 oMLX 未同时驻留多余大模型，或稍候重试。"
                            )
                        raise RuntimeError(
                            f"本地大模型服务繁忙或暂不可用 (HTTP {status_code})：{detail}"
                        )
                    if status_code == 507:
                        current_max_tokens = min(current_max_tokens, 4096)
                    delay_s = self.transient_retry_delays[t_idx]
                    if delay_s > 0:
                        await asyncio.sleep(delay_s)

                assert resp is not None
                status_code = getattr(resp, "status_code", 200)
                if status_code >= 400:
                    detail = _extract_http_error_detail(resp)
                    raise RuntimeError(f"本地大模型服务异常 (HTTP {status_code})：{detail}")
                body = resp.json()
                choice = body["choices"][0]
                finish_reason = choice.get("finish_reason")
                msg = choice["message"]
                raw_text = (msg.get("content") or "").strip()
                if not raw_text and msg.get("reasoning_content"):
                    last_err = ValueError("模型思考内容过长且未返回有效正文 JSON")
                    messages.append(
                        {
                            "role": "user",
                            "content": "请简短收敛思考并直接输出纯 JSON 对象，不要留空内容。",
                        }
                    )
                    continue

                cleaned = _strip_reasoning_and_fences(raw_text)
                try:
                    data = json.loads(cleaned)
                    return schema.model_validate(data)
                except (json.JSONDecodeError, ValidationError) as err:
                    last_err = err
                    if finish_reason == "length":
                        current_max_tokens = max(current_max_tokens, 12288)
                        messages.append(
                            {
                                "role": "user",
                                "content": (
                                    "上一次输出因超过长度上限被截断，请大幅精简多余空格换行，"
                                    "用紧凑单行 JSON 输出完整闭合对象，不要包含任何多余文字。"
                                ),
                            }
                        )
                    else:
                        messages.append({"role": "assistant", "content": raw_text})
                        messages.append(
                            {
                                "role": "user",
                                "content": (
                                    "上一次输出的 JSON 格式或字段校验失败，请仅输出修正后的纯 JSON 对象，"
                                    f"不要任何额外说明。错误信息：{err}"
                                ),
                            }
                        )

        raise ValueError(f"模型未能输出符合 {schema.__name__} 结构的合法 JSON：{last_err}")
