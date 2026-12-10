"""Pure rendering helpers: subtitle cue building and txt/srt/vtt output."""

from __future__ import annotations

from typing import Any, Iterable

SENTENCE_END = ".?!。？！"
# Tokens that must not be preceded by a space (closing punctuation).
NO_SPACE_BEFORE = "、。，．？！,.;:!?…"

# Han, Hiragana, Katakana (incl. half-width and CJK extension A).
_CJK_RANGES = (
    (0x3040, 0x30FF),
    (0x3400, 0x4DBF),
    (0x4E00, 0x9FFF),
    (0xFF66, 0xFF9F),
)


def _is_cjk(char: str) -> bool:
    code = ord(char)
    return any(low <= code <= high for low, high in _CJK_RANGES)


def _needs_space(previous: str, following: str) -> bool:
    if not previous or not following:
        return False
    if _is_cjk(previous[-1]) and _is_cjk(following[0]):
        return False
    if following[0] in NO_SPACE_BEFORE:
        return False
    return True


def join_tokens(tokens: Iterable[str]) -> str:
    tokens = list(tokens)
    if not tokens:
        return ""
    parts = [tokens[0]]
    for previous, token in zip(tokens, tokens[1:]):
        parts.append(" " if _needs_space(previous, token) else "")
        parts.append(token)
    return "".join(parts)


def _clean_words(segment: dict[str, Any]) -> list[dict[str, Any]]:
    words: list[dict[str, Any]] = []
    for raw in segment.get("words") or []:
        if not isinstance(raw, dict):
            continue
        text = str(raw.get("text") or raw.get("word") or "").strip()
        if not text:
            continue
        start = _as_float(raw.get("start"), 0.0)
        end = _as_float(raw.get("end"), start)
        words.append({"text": text, "start": start, "end": end})
    return words


def _as_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _make_cue(start: float, end: float, text: str) -> dict[str, Any]:
    start = max(0.0, start)
    end = max(0.0, end)
    if end <= start:
        end = start + 0.01
    return {"start": start, "end": end, "text": text}


def build_cues(
    result: dict[str, Any],
    max_chars: int = 42,
    max_duration: float = 6.0,
    max_gap: float = 0.8,
) -> list[dict[str, Any]]:
    """Split a transcription result into short subtitle cues.

    Cues are built from word timestamps so they never exceed ``max_chars`` or
    ``max_duration`` (unless a single word is longer than that), never bridge a
    silence longer than ``max_gap`` and break after sentence punctuation.
    Segments without words fall back to one cue per segment.
    """

    cues: list[dict[str, Any]] = []
    for segment in result.get("segments") or []:
        if not isinstance(segment, dict):
            continue
        words = _clean_words(segment)
        if not words:
            text = str(segment.get("text") or "").strip()
            if text:
                start = _as_float(segment.get("start"), 0.0)
                end = _as_float(segment.get("end"), start)
                cues.append(_make_cue(start, end, text))
            continue

        tokens: list[str] = []
        cue_start = 0.0
        cue_end = 0.0

        def flush() -> None:
            nonlocal tokens
            if tokens:
                cues.append(_make_cue(cue_start, cue_end, join_tokens(tokens)))
                tokens = []

        for word in words:
            text = word["text"]
            if tokens:
                projected = join_tokens([*tokens, text])
                gap = word["start"] - cue_end
                if (
                    gap > max_gap
                    or len(projected) > max_chars
                    or (word["end"] - cue_start) > max_duration
                    or tokens[-1][-1] in SENTENCE_END
                ):
                    flush()
            if not tokens:
                cue_start = word["start"]
                cue_end = word["end"]
            else:
                cue_end = word["end"]
            tokens.append(text)
        flush()

    return cues


def to_txt(result: dict[str, Any]) -> str:
    text = str(result.get("text") or "")
    return text.rstrip("\n") + "\n"


def bilingual_cues(
    original: list[dict[str, Any]], translated: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Pair original and translated cues, translated text first.

    Timings always come from the original cue. Cues are paired by index up to
    the shorter of the two lists; identical texts are not duplicated.
    """

    cues: list[dict[str, Any]] = []
    for source, target in zip(original, translated):
        original_text = str(source.get("text") or "")
        translated_text = str(target.get("text") or "")
        text = (
            original_text
            if translated_text.strip() == original_text.strip()
            else f"{translated_text}\n{original_text}"
        )
        cues.append(
            {
                "start": source["start"],
                "end": source["end"],
                "text": text,
            }
        )
    return cues


def cues_to_txt(cues: Iterable[dict[str, Any]]) -> str:
    """Render cues as paragraphs separated by a blank line."""

    return "\n\n".join(str(cue["text"]) for cue in cues) + "\n"


def _timestamp(seconds: float, separator: str = ",") -> str:
    total_ms = int(round(max(0.0, seconds) * 1000))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{millis:03d}"


def to_srt(cues: Iterable[dict[str, Any]]) -> str:
    lines: list[str] = []
    for index, cue in enumerate(cues, start=1):
        lines.append(str(index))
        lines.append(
            f"{_timestamp(cue['start'])} --> {_timestamp(cue['end'])}"
        )
        lines.append(str(cue["text"]))
        lines.append("")
    return "\n".join(lines)


def to_vtt(cues: Iterable[dict[str, Any]]) -> str:
    lines: list[str] = ["WEBVTT", ""]
    for cue in cues:
        lines.append(
            f"{_timestamp(cue['start'], '.')} --> {_timestamp(cue['end'], '.')}"
        )
        lines.append(str(cue["text"]))
        lines.append("")
    return "\n".join(lines)
