"""Tests for the OpenAI-compatible subtitle translator."""

from __future__ import annotations

import json

import httpx
import pytest
import respx

import app.translator as translator_module
from app.translator import TranslationError, Translator, translate_cues

BASE = "http://llm.test"
URL = f"{BASE}/chat/completions"


@pytest.fixture(autouse=True)
def _no_retry_delay(monkeypatch):
    monkeypatch.setattr(translator_module, "RETRY_DELAY_S", 0.0)


def completion(content: str) -> httpx.Response:
    return httpx.Response(
        200, json={"choices": [{"message": {"content": content}}]}
    )


def request_lines(request: httpx.Request) -> tuple[str, list[str]]:
    payload = json.loads(request.content)
    user = payload["messages"][1]["content"]
    section = user.split("Translate these ", 1)[1]
    header, rest = section.split(" lines:\n", 1)
    lines = json.loads(rest)
    assert int(header) == len(lines)
    return user, lines


def echo(request: httpx.Request) -> httpx.Response:
    _, lines = request_lines(request)
    return completion(
        json.dumps([f"T:{line}" for line in lines], ensure_ascii=False)
    )


def system_message(request: httpx.Request) -> str:
    payload = json.loads(request.content)
    return payload["messages"][0]["content"]


def sequence(*responses):
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        return queue.pop(0)

    return handler


@respx.mock
async def test_batches_and_carries_three_context_lines():
    lines = [f"line {i}" for i in range(30)]
    route = respx.post(URL).mock(side_effect=echo)
    translator = Translator(BASE, "model", batch_size=25)

    translated, warnings = await translator.translate_lines(lines, "en", "ko")

    assert translated == [f"T:{line}" for line in lines]
    assert warnings == []
    assert route.call_count == 2

    first_user, first_lines = request_lines(route.calls[0].request)
    assert first_lines == lines[:25]
    assert not first_user.startswith("Context")

    second_user, second_lines = request_lines(route.calls[1].request)
    assert second_lines == lines[25:]
    assert second_user.startswith(
        "Context (previous lines, do not translate):\n"
    )
    context = second_user.split("\n\nTranslate these", 1)[0]
    assert context.splitlines()[1:] == lines[22:25]


@respx.mock
async def test_auto_source_prompt_handles_mixed_languages():
    route = respx.post(URL).mock(side_effect=echo)

    await Translator(BASE, "model").translate_lines(["hi"], "auto", "ko")

    system = system_message(route.calls.last.request)
    assert "may be in different languages" in system
    assert "return it unchanged" in system


@respx.mock
async def test_known_source_prompt_names_languages():
    route = respx.post(URL).mock(side_effect=echo)

    await Translator(BASE, "model").translate_lines(["hi"], "en", "ko")

    system = system_message(route.calls.last.request)
    assert "from English into Korean" in system
    assert "different languages" not in system


def test_parse_array_handles_fences_and_think_blocks():
    assert translator_module._parse_array(
        '```json\n["a", "b"]\n```', 2
    ) == ["a", "b"]
    assert translator_module._parse_array(
        '<think\nreasoning here\n</think >\n["가", "나"]', 2
    ) == ["가", "나"]


def test_parse_array_rejects_bad_payloads():
    assert translator_module._parse_array("not json", 1) is None
    assert translator_module._parse_array('["only"]', 2) is None
    assert translator_module._parse_array("[1, 2]", 2) == ["1", "2"]
    assert translator_module._parse_array("[true]", 1) is None


@respx.mock
async def test_wrong_length_reply_is_retried():
    route = respx.post(URL).mock(
        side_effect=sequence(
            completion('["one"]'), completion('["가", "나"]')
        )
    )
    translator = Translator(BASE, "model")

    translated, warnings = await translator.translate_lines(
        ["a", "b"], "en", "ko"
    )

    assert translated == ["가", "나"]
    assert warnings == []
    assert route.call_count == 2


@respx.mock
async def test_persistently_bad_reply_splits_and_keeps_original():
    route = respx.post(URL).mock(return_value=completion("still not json"))
    translator = Translator(BASE, "model")

    translated, warnings = await translator.translate_lines(
        ["hello", "world"], "en", "ko"
    )

    assert translated == ["hello", "world"]
    assert warnings == [
        "line 1 could not be translated; kept the original",
        "line 2 could not be translated; kept the original",
    ]
    assert route.call_count == 6


@respx.mock
async def test_empty_translation_for_non_empty_line_is_bad():
    route = respx.post(URL).mock(
        side_effect=sequence(completion('[""]'), completion('["번역"]'))
    )
    translator = Translator(BASE, "model")

    translated, warnings = await translator.translate_lines(
        ["hi"], "en", "ko"
    )

    assert translated == ["번역"]
    assert warnings == []
    assert route.call_count == 2


@respx.mock
async def test_server_error_is_retried_once():
    route = respx.post(URL).mock(
        side_effect=sequence(
            httpx.Response(500, json={"detail": "boom"}),
            completion('["번역"]'),
        )
    )

    translated, warnings = await Translator(
        BASE, "model"
    ).translate_lines(["hi"], "en", "ko")

    assert translated == ["번역"]
    assert warnings == []
    assert route.call_count == 2


@respx.mock
async def test_two_server_errors_raise():
    route = respx.post(URL).mock(
        return_value=httpx.Response(500, json={"detail": "boom"})
    )

    with pytest.raises(TranslationError) as excinfo:
        await Translator(BASE, "model").translate_lines(["hi"], "en", "ko")

    assert "request failed" in str(excinfo.value)
    assert route.call_count == 2


@respx.mock
async def test_client_error_raises_immediately():
    route = respx.post(URL).mock(
        return_value=httpx.Response(400, json={"detail": "bad request"})
    )

    with pytest.raises(TranslationError) as excinfo:
        await Translator(BASE, "model").translate_lines(["hi"], "en", "ko")

    assert "bad request" in str(excinfo.value)
    assert route.call_count == 1


@respx.mock
async def test_authorization_header_used_when_key_set():
    route = respx.post(URL).mock(side_effect=echo)

    await Translator(BASE, "model", api_key="sk-test").translate_lines(
        ["hi"], "en", "ko"
    )

    assert (
        route.calls.last.request.headers["authorization"] == "Bearer sk-test"
    )


@respx.mock
async def test_no_authorization_header_without_key():
    route = respx.post(URL).mock(side_effect=echo)

    await Translator(BASE, "model").translate_lines(["hi"], "en", "ko")

    assert route.calls.last.request.headers.get("authorization") is None


@respx.mock(assert_all_called=False)
async def test_empty_input_makes_no_request():
    route = respx.post(URL).mock(return_value=completion("[]"))

    assert await Translator(BASE, "model").translate_lines(
        [], "en", "ko"
    ) == ([], [])

    assert not route.called


@respx.mock(assert_all_called=False)
async def test_same_language_makes_no_calls():
    route = respx.post(URL).mock(return_value=completion("[]"))
    cues = [
        {"start": 0.0, "end": 1.0, "text": "안녕"},
        {"start": 1.0, "end": 2.0, "text": "반가워"},
    ]

    translation = await translate_cues(
        Translator(BASE, "model"), cues, "ko", "ko"
    )

    assert not route.called
    assert translation["model"] is None
    assert translation["cues"] == cues
    assert translation["text"] == "안녕 반가워"
    assert translation["warnings"] == []


@respx.mock(assert_all_called=False)
async def test_same_language_without_translator_makes_no_calls():
    route = respx.post(URL).mock(return_value=completion("[]"))
    cues = [
        {"start": 0.0, "end": 1.0, "text": "hello"},
        {"start": 1.0, "end": 2.0, "text": "world"},
    ]

    translation = await translate_cues(None, cues, "en", "en")

    assert not route.called
    assert translation["model"] is None
    assert translation["cues"] == cues
    assert translation["text"] == "hello world"
    assert translation["warnings"] == []


@respx.mock(assert_all_called=False)
async def test_missing_translator_raises_when_languages_differ():
    route = respx.post(URL).mock(return_value=completion("[]"))
    cues = [{"start": 0.0, "end": 1.0, "text": "hello"}]

    with pytest.raises(TranslationError) as excinfo:
        await translate_cues(None, cues, "en", "ko")

    assert "translation is not configured" in str(excinfo.value)
    assert not route.called


@respx.mock
async def test_translate_cues_builds_object():
    respx.post(URL).mock(side_effect=echo)
    cues = [
        {"start": 0.0, "end": 1.0, "text": "hello"},
        {"start": 1.0, "end": 2.0, "text": "world"},
    ]

    translation = await translate_cues(
        Translator(BASE, "model"), cues, "en", "ko"
    )

    assert translation["language"] == "ko"
    assert translation["source_language"] == "en"
    assert translation["model"] == "model"
    assert translation["cues"] == [
        {"start": 0.0, "end": 1.0, "text": "T:hello"},
        {"start": 1.0, "end": 2.0, "text": "T:world"},
    ]
    assert translation["text"] == "T:hello T:world"
    assert isinstance(translation["processing_seconds"], float)
    assert translation["warnings"] == []


@respx.mock
async def test_translate_cues_joins_cjk_without_spaces():
    respx.post(URL).mock(side_effect=echo)
    cues = [
        {"start": 0.0, "end": 1.0, "text": "a"},
        {"start": 1.0, "end": 2.0, "text": "b"},
    ]

    translation = await translate_cues(
        Translator(BASE, "model"), cues, "en", "ja"
    )

    assert translation["text"] == "T:aT:b"
