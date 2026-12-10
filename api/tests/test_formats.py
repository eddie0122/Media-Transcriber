"""Unit tests for the pure cue/format helpers."""

from __future__ import annotations

from app.formats import (
    bilingual_cues,
    build_cues,
    cues_to_txt,
    to_srt,
    to_txt,
    to_vtt,
)


def result(*segments):
    return {"text": " ".join(s.get("text", "") for s in segments), "segments": list(segments)}


def segment(words, text="", start=0.0, end=None):
    if end is None:
        end = words[-1]["end"] if words else start
    return {"start": start, "end": end, "text": text, "words": words}


def word(text, start, end):
    return {"word": text, "start": start, "end": end}


def cue_texts(cues):
    return [cue["text"] for cue in cues]


def test_korean_words_are_space_separated():
    words = [word("성원이", 0.0, 0.4), word("오늘", 0.5, 0.9), word("회의", 1.0, 1.4)]
    cues = build_cues(result(segment(words)))
    assert cue_texts(cues) == ["성원이 오늘 회의"]


def test_japanese_tokens_have_no_spaces():
    words = [word("今日", 0.0, 0.3), word("は", 0.3, 0.5), word("会議", 0.5, 0.8), word("です", 0.8, 1.1)]
    cues = build_cues(result(segment(words)))
    assert cue_texts(cues) == ["今日は会議です"]


def test_chinese_tokens_have_no_spaces():
    words = [word("我们", 0.0, 0.3), word("今天", 0.3, 0.6), word("开会", 0.6, 0.9)]
    cues = build_cues(result(segment(words)))
    assert cue_texts(cues) == ["我们今天开会"]


def test_mixed_script_keeps_space_before_hiragana():
    words = [word("GPU", 0.0, 0.5), word("を", 0.5, 0.8)]
    cues = build_cues(result(segment(words)))
    assert cue_texts(cues) == ["GPU を"]


def test_no_space_before_punctuation_token():
    words = [word("はい", 0.0, 0.3), word("。", 0.3, 0.4)]
    cues = build_cues(result(segment(words)))
    assert cue_texts(cues) == ["はい。"]


def test_split_on_max_chars():
    words = [
        word("one", 0.0, 0.2),
        word("two", 0.3, 0.5),
        word("three", 0.6, 0.8),
        word("four", 0.9, 1.1),
        word("five", 1.2, 1.4),
    ]
    cues = build_cues(result(segment(words)), max_chars=10)
    assert cue_texts(cues) == ["one two", "three four", "five"]


def test_split_on_max_duration():
    words = [word(f"w{i}", float(i), float(i + 1)) for i in range(5)]
    cues = build_cues(result(segment(words)), max_duration=2.5)
    assert cue_texts(cues) == ["w0 w1", "w2 w3", "w4"]
    assert cues[0]["start"] == 0.0
    assert cues[0]["end"] == 2.0


def test_split_on_gap():
    words = [word("before", 0.0, 1.0), word("after", 2.0, 3.0)]
    cues = build_cues(result(segment(words)))
    assert cue_texts(cues) == ["before", "after"]


def test_split_after_sentence_punctuation():
    words = [
        word("Hello.", 0.0, 0.5),
        word("Again", 0.6, 1.0),
        word("?", 1.0, 1.1),
        word("Next", 1.2, 1.5),
    ]
    cues = build_cues(result(segment(words)))
    assert cue_texts(cues) == ["Hello.", "Again?", "Next"]


def test_segment_without_words_becomes_one_cue():
    seg = {"start": 5.0, "end": 7.0, "text": "just text", "words": []}
    cues = build_cues(result(seg))
    assert cues == [{"start": 5.0, "end": 7.0, "text": "just text"}]


def test_empty_segments_are_skipped():
    seg = {"start": 1.0, "end": 2.0, "text": "   ", "words": [word("", 1.0, 2.0)]}
    assert build_cues(result(seg)) == []


def test_cue_end_is_always_after_start():
    words = [word("x", 1.0, 1.0)]
    cues = build_cues(result(segment(words)))
    assert len(cues) == 1
    assert cues[0]["end"] > cues[0]["start"]


def test_negative_timestamps_are_clamped():
    words = [word("x", -1.0, 0.5)]
    cues = build_cues(result(segment(words)))
    assert cues[0]["start"] == 0.0
    assert cues[0]["end"] == 0.5


def test_to_txt_has_trailing_newline():
    assert to_txt({"text": "hello"}) == "hello\n"
    assert to_txt({"text": "hello\n"}) == "hello\n"
    assert to_txt({"text": ""}) == "\n"


def test_to_srt_exact_output():
    cues = [
        {"start": 0.0, "end": 1.5, "text": "Hello"},
        {"start": 2.0, "end": 3.25, "text": "World"},
    ]
    expected = (
        "1\n"
        "00:00:00,000 --> 00:00:01,500\n"
        "Hello\n"
        "\n"
        "2\n"
        "00:00:02,000 --> 00:00:03,250\n"
        "World\n"
    )
    assert to_srt(cues) == expected


def test_to_vtt_exact_output():
    cues = [
        {"start": 0.0, "end": 1.5, "text": "Hello"},
        {"start": 2.0, "end": 3.25, "text": "World"},
    ]
    expected = (
        "WEBVTT\n"
        "\n"
        "00:00:00.000 --> 00:00:01.500\n"
        "Hello\n"
        "\n"
        "00:00:02.000 --> 00:00:03.250\n"
        "World\n"
    )
    assert to_vtt(cues) == expected


def test_timestamp_hours():
    cues = [{"start": 0.0, "end": 3661.5, "text": "x"}]
    srt = to_srt(cues)
    assert "00:00:00,000 --> 01:01:01,500" in srt
    vtt = to_vtt(cues)
    assert "00:00:00.000 --> 01:01:01.500" in vtt


def test_bilingual_cues_puts_translation_first():
    original = [
        {"start": 0.0, "end": 1.0, "text": "안녕하세요."},
        {"start": 1.0, "end": 2.0, "text": "반갑습니다."},
    ]
    translated = [
        {"start": 0.0, "end": 1.0, "text": "Hello."},
        {"start": 1.0, "end": 2.0, "text": "Nice to meet you."},
    ]
    cues = bilingual_cues(original, translated)
    assert cues == [
        {"start": 0.0, "end": 1.0, "text": "Hello.\n안녕하세요."},
        {"start": 1.0, "end": 2.0, "text": "Nice to meet you.\n반갑습니다."},
    ]


def test_bilingual_cues_keeps_one_line_when_equal():
    original = [{"start": 0.0, "end": 1.0, "text": "Hello."}]
    translated = [{"start": 0.0, "end": 1.0, "text": "Hello. "}]
    assert bilingual_cues(original, translated) == [
        {"start": 0.0, "end": 1.0, "text": "Hello."}
    ]


def test_bilingual_cues_uses_original_timings_and_pairs_by_index():
    original = [
        {"start": 0.0, "end": 1.0, "text": "a"},
        {"start": 1.0, "end": 2.0, "text": "b"},
        {"start": 2.0, "end": 3.0, "text": "c"},
    ]
    translated = [{"start": 9.0, "end": 9.5, "text": "A"}]
    assert bilingual_cues(original, translated) == [
        {"start": 0.0, "end": 1.0, "text": "A\na"}
    ]


def test_cues_to_txt_separates_paragraphs():
    cues = [
        {"start": 0.0, "end": 1.0, "text": "Hello."},
        {"start": 1.0, "end": 2.0, "text": "Bye."},
    ]
    assert cues_to_txt(cues) == "Hello.\n\nBye.\n"
    assert cues_to_txt([]) == "\n"
