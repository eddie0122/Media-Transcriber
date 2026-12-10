#!/usr/bin/env python3
"""Character error rate (CER) between a reference and a hypothesis.

Both inputs may be plain text or SRT. SRT numbering and timestamp lines are
stripped, whitespace and punctuation are ignored, and the remaining characters
are compared with a Levenshtein distance.
"""

import argparse
import re
import sys
import unicodedata
from pathlib import Path

_TAG_RE = re.compile(r"<[^>]+>")


def _read(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8-sig", errors="replace")
    except OSError as exc:
        sys.exit(f"error: cannot read {path}: {exc}")


def normalize(path: str, text: str) -> str:
    """Return comparable characters: no whitespace, no punctuation."""
    is_subtitle = path.lower().endswith((".srt", ".vtt")) or "-->" in text
    lines = []
    for raw in text.splitlines():
        line = _TAG_RE.sub("", raw).strip()
        if is_subtitle:
            if "-->" in line:
                continue
            if line.isdigit():
                continue
            if line.upper() == "WEBVTT":
                continue
        lines.append(line)
    joined = " ".join(lines)

    chars = []
    for char in joined:
        if char.isspace():
            continue
        category = unicodedata.category(char)
        if category.startswith("P") or category.startswith("Z"):
            continue
        chars.append(char)
    return "".join(chars)


def levenshtein(reference: str, hypothesis: str) -> int:
    # Keep the shorter string in the rows so memory is O(min(n, m)).
    if len(reference) < len(hypothesis):
        reference, hypothesis = hypothesis, reference
    previous = list(range(len(hypothesis) + 1))
    for i, ref_char in enumerate(reference, start=1):
        current = [i]
        for j, hyp_char in enumerate(hypothesis, start=1):
            substitution = previous[j - 1] + (ref_char != hyp_char)
            current.append(
                min(previous[j] + 1, current[j - 1] + 1, substitution)
            )
        previous = current
    return previous[-1]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compute the character error rate (CER) between a "
        "reference and a hypothesis transcript.",
        epilog="Example: python3 scripts/cer.py out/reference.srt "
        "out/meeting_korean.txt",
    )
    parser.add_argument("reference", help="reference .srt or .txt file")
    parser.add_argument("hypothesis", help="hypothesis .txt or .srt file")
    args = parser.parse_args()

    ref_text = normalize(args.reference, _read(args.reference))
    hyp_text = normalize(args.hypothesis, _read(args.hypothesis))
    if not ref_text:
        sys.exit("error: the reference contains no comparable characters")

    distance = levenshtein(ref_text, hyp_text)
    rate = distance / len(ref_text) * 100
    print(
        f"CER: {rate:.2f}%  "
        f"(ref {len(ref_text)} chars, hyp {len(hyp_text)} chars)"
    )


if __name__ == "__main__":
    main()
