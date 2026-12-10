"""Subtitle translation through an OpenAI-compatible chat completions API."""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any

import httpx

# Seconds to wait before retrying a failed request; tests set this to 0.
RETRY_DELAY_S = 2.0

# This many lines before a batch are sent as untranslated context.
CONTEXT_LINES = 3

LANGUAGE_NAMES = {
    "ko": "Korean",
    "en": "English",
    "ja": "Japanese",
    "zh": "Chinese (Simplified)",
}

_THINK_RE = re.compile(r"<think\b.*?</think\s*>", re.DOTALL | re.IGNORECASE)
_FENCE_RE = re.compile(r"```[A-Za-z0-9_-]*")


class TranslationError(Exception):
    """Raised when the translation service is unreachable or rejects a request."""


class Translator:
    """Translate subtitle lines with an OpenAI-compatible chat endpoint."""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        batch_size: int = 25,
        timeout: float = 300.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.batch_size = max(1, int(batch_size))
        self.timeout = timeout
        self.transport = transport

    async def translate_lines(
        self, lines: list[str], source: str, target: str
    ) -> tuple[list[str], list[str]]:
        """Translate ``lines``, returning the texts and any warnings."""

        if not lines:
            return [], []
        translated: list[str] = []
        warnings: list[str] = []
        step = self.batch_size
        timeout = httpx.Timeout(self.timeout, connect=10)
        async with httpx.AsyncClient(
            timeout=timeout, transport=self.transport
        ) as client:
            for start in range(0, len(lines), step):
                batch = list(lines[start : start + step])
                context = list(lines[max(0, start - CONTEXT_LINES) : start])
                translated.extend(
                    await self._translate_batch(
                        client, batch, context, source, target, start, warnings
                    )
                )
        return translated, warnings

    async def _translate_batch(
        self,
        client: httpx.AsyncClient,
        batch: list[str],
        context: list[str],
        source: str,
        target: str,
        offset: int,
        warnings: list[str],
    ) -> list[str]:
        for _ in range(2):
            content = await self._request(
                client, batch, context, source, target
            )
            parsed = _parse_array(content, len(batch))
            if parsed is not None and any(
                not text and line.strip()
                for text, line in zip(parsed, batch)
            ):
                parsed = None
            if parsed is not None:
                return parsed
        if len(batch) > 1:
            middle = len(batch) // 2
            left = await self._translate_batch(
                client,
                batch[:middle],
                context,
                source,
                target,
                offset,
                warnings,
            )
            right = await self._translate_batch(
                client,
                batch[middle:],
                (context + batch[:middle])[-CONTEXT_LINES:],
                source,
                target,
                offset + middle,
                warnings,
            )
            return left + right
        warnings.append(
            f"line {offset + 1} could not be translated; kept the original"
        )
        return [batch[0]]

    async def _request(
        self,
        client: httpx.AsyncClient,
        batch: list[str],
        context: list[str],
        source: str,
        target: str,
    ) -> str:
        payload = {
            "model": self.model,
            "temperature": 0.2,
            "messages": [
                {
                    "role": "system",
                    "content": _system_prompt(source, target, len(batch)),
                },
                {"role": "user", "content": _user_prompt(batch, context)},
            ],
        }
        headers: dict[str, str] = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        last_error = "unknown error"
        for attempt in range(2):
            if attempt:
                await asyncio.sleep(RETRY_DELAY_S)
            try:
                response = await client.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers=headers,
                )
            except httpx.HTTPError as exc:
                last_error = str(exc) or exc.__class__.__name__
                continue
            if 400 <= response.status_code < 500:
                raise TranslationError(
                    "translation service returned "
                    f"{response.status_code}: {_detail(response)}"
                )
            if response.status_code != 200:
                last_error = (
                    "translation service returned "
                    f"{response.status_code}: {_detail(response)}"
                )
                continue
            try:
                data = response.json()
            except ValueError:
                last_error = "translation service returned invalid JSON"
                continue
            try:
                content = data["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError):
                last_error = (
                    "translation service returned an unexpected payload"
                )
                continue
            return str(content or "")
        raise TranslationError(
            f"translation service request failed: {last_error}"
        )


def _system_prompt(source: str, target: str, count: int) -> str:
    target_name = LANGUAGE_NAMES.get(target, target)
    if source in LANGUAGE_NAMES:
        instruction = (
            f"Translate each subtitle line from {LANGUAGE_NAMES[source]} "
            f"into {target_name}. "
        )
    else:
        instruction = (
            "The lines may be in different languages (for example Korean, "
            "English, Japanese or Chinese, sometimes mixed within one video). "
            f"Translate each line into {target_name}. "
            f"If a line is already in {target_name}, return it unchanged. "
        )
    return (
        "You are a professional subtitle translator. "
        + instruction
        + "Keep the meaning natural and concise for subtitles. "
        "Do not merge, split, reorder or skip lines. "
        "Reply with ONLY a JSON array of strings with exactly "
        f"{count} items, one per input line, in the same order."
    )


def _user_prompt(batch: list[str], context: list[str]) -> str:
    parts: list[str] = []
    if context:
        parts.append(
            "Context (previous lines, do not translate):\n"
            + "\n".join(context)
        )
    parts.append(
        f"Translate these {len(batch)} lines:\n"
        + json.dumps(batch, ensure_ascii=False)
    )
    return "\n\n".join(parts)


def _parse_array(content: str, expected: int) -> list[str] | None:
    if not content:
        return None
    text = _THINK_RE.sub("", content)
    text = _FENCE_RE.sub("", text)
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end < start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except (TypeError, ValueError):
        return None
    if not isinstance(parsed, list) or len(parsed) != expected:
        return None
    items: list[str] = []
    for item in parsed:
        if isinstance(item, str):
            items.append(item.strip())
        elif isinstance(item, (int, float)) and not isinstance(item, bool):
            items.append(str(item).strip())
        else:
            return None
    return items


def _detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict) and payload.get("detail") is not None:
        return str(payload["detail"])
    return (response.text or "").strip() or response.reason_phrase


async def translate_cues(
    translator: Translator | None,
    cues: list[dict[str, Any]],
    source: str,
    target: str,
) -> dict[str, Any]:
    """Translate ``cues`` and build the ``translation`` result object."""

    started = time.perf_counter()
    lines = [str(cue.get("text") or "") for cue in cues]
    if source == target:
        translated = list(lines)
        warnings: list[str] = []
        model = None
    else:
        if translator is None:
            raise TranslationError("translation is not configured")
        translated, warnings = await translator.translate_lines(
            lines, source, target
        )
        model = translator.model or None
    translated_cues = [
        {
            "start": cue["start"],
            "end": cue["end"],
            "text": (
                translated[index]
                if index < len(translated)
                else str(cue.get("text") or "")
            ),
        }
        for index, cue in enumerate(cues)
    ]
    texts = [cue["text"] for cue in translated_cues]
    text = "".join(texts) if target in {"ja", "zh"} else " ".join(texts)
    return {
        "language": target,
        "source_language": source,
        "model": model,
        "cues": translated_cues,
        "text": text,
        "processing_seconds": round(time.perf_counter() - started, 3),
        "warnings": list(warnings),
    }
