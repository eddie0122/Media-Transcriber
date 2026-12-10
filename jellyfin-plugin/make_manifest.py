"""Write a Jellyfin plugin repository manifest from built plugin zips.

Usage:
    python3 make_manifest.py <repo_dir> [--changelog TEXT]

The repository directory holds ``MediaTranscriber_<version>.zip`` files (the
plugin DLL flat at the zip root) and the generated ``manifest.json``.
``sourceUrl`` values are relative file names; the Media Transcriber API rewrites
them to absolute URLs when it serves the manifest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Keep in sync with build.yaml.
GUID = "b29aba95-1ba7-4a01-aa64-bbf0bac84fc6"
NAME = "Media Transcriber"
OVERVIEW = "AI-generated subtitles from the Media Transcriber API."
DESCRIPTION = (
    "Registers a native Jellyfin subtitle provider that offers \"AI transcription\" "
    "and \"AI translation\" in the subtitle search dialog. The requested subtitle "
    "language is the destination; the source language is chosen by picking a result, "
    "with one result per source language (ko, en, ja, zh) plus an \"auto\" result that "
    "detects the spoken language per segment for mixed-language videos. The audio track "
    "is extracted with Jellyfin's ffmpeg, uploaded to a self-hosted Media Transcriber "
    "API, and the returned SRT is saved by Jellyfin like any other downloaded subtitle. "
    "Translation results transcribe the audio in its own language and translate it into "
    "the requested one, either as translation-only or bilingual subtitles."
)
OWNER = "Media Transcriber"
CATEGORY = "Subtitles"
TARGET_ABI = "10.11.0.0"

ZIP_RE = re.compile(r"MediaTranscriber_(\d+\.\d+\.\d+\.\d+)\.zip\Z")
TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
DEFAULT_CHANGELOG = "Version {version}"


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _checksum(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _timestamp(mtime: float) -> str:
    return datetime.fromtimestamp(mtime, tz=timezone.utc).strftime(TIMESTAMP_FORMAT)


def _existing_versions(repo_dir: Path) -> dict[str, dict[str, Any]]:
    """Return version -> entry from an existing manifest, if readable."""

    manifest_path = repo_dir / "manifest.json"
    if not manifest_path.is_file():
        return {}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, list):
        return {}

    versions: dict[str, dict[str, Any]] = {}
    for package in data:
        if not isinstance(package, dict) or package.get("guid") != GUID:
            continue
        for entry in package.get("versions", []) or []:
            if isinstance(entry, dict) and isinstance(entry.get("version"), str):
                versions[entry["version"]] = entry
    return versions


def _find_zips(repo_dir: Path) -> list[tuple[str, Path]]:
    candidates = list(repo_dir.iterdir()) if repo_dir.is_dir() else []
    zips: list[tuple[str, Path]] = []
    for path in candidates:
        match = ZIP_RE.fullmatch(path.name)
        if match and path.is_file():
            zips.append((match.group(1), path))
    zips.sort(key=lambda item: _version_key(item[0]), reverse=True)
    return zips


def build_manifest(repo_dir: Path | str, changelog: str | None = None) -> list:
    """Build the manifest package list for *repo_dir* without writing it."""

    repo_dir = Path(repo_dir)
    zips = _find_zips(repo_dir)
    if not zips:
        raise ValueError(f"no MediaTranscriber_<version>.zip in {repo_dir}")

    existing = _existing_versions(repo_dir)
    newest = _version_key(zips[0][0])
    versions = []

    for version, path in zips:
        checksum = _checksum(path)
        old = existing.get(version)
        if old is not None:
            changelog_text = old.get("changelog") or DEFAULT_CHANGELOG.format(
                version=version
            )
            if old.get("checksum") == checksum and old.get("timestamp"):
                timestamp = old["timestamp"]
            else:
                # Rebuilt zip: refresh checksum/timestamp but keep the changelog.
                timestamp = _timestamp(path.stat().st_mtime)
        else:
            if changelog and _version_key(version) == newest:
                changelog_text = changelog
            else:
                changelog_text = DEFAULT_CHANGELOG.format(version=version)
            timestamp = _timestamp(path.stat().st_mtime)

        versions.append(
            {
                "version": version,
                "changelog": changelog_text,
                "targetAbi": TARGET_ABI,
                "sourceUrl": path.name,
                "checksum": checksum,
                "timestamp": timestamp,
            }
        )

    return [
        {
            "guid": GUID,
            "name": NAME,
            "overview": OVERVIEW,
            "description": DESCRIPTION,
            "owner": OWNER,
            "category": CATEGORY,
            "imageUrl": "",
            "versions": versions,
        }
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Write a Jellyfin plugin repository manifest.json."
    )
    parser.add_argument("repo_dir", help="directory with MediaTranscriber_*.zip")
    parser.add_argument(
        "--changelog",
        default=None,
        help="changelog for the newest version (older ones keep theirs)",
    )
    args = parser.parse_args(argv)

    repo_dir = Path(args.repo_dir)
    try:
        manifest = build_manifest(repo_dir, args.changelog)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    manifest_path = repo_dir / "manifest.json"
    tmp_path = repo_dir / "manifest.json.tmp"
    tmp_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    os.replace(tmp_path, manifest_path)

    newest = manifest[0]["versions"][0]["version"]
    count = len(manifest[0]["versions"])
    print(f"Wrote {manifest_path} ({count} version(s), newest {newest})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
