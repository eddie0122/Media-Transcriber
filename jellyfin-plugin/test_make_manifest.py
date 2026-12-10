"""Tests for the Jellyfin plugin repository manifest generator."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("make_manifest.py")
_spec = importlib.util.spec_from_file_location("make_manifest", MODULE_PATH)
assert _spec is not None and _spec.loader is not None
make_manifest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(make_manifest)

TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def write_zip(repo: Path, version: str, data: bytes = b"fake zip bytes") -> Path:
    path = repo / f"MediaTranscriber_{version}.zip"
    path.write_bytes(data)
    return path


def read_manifest(repo: Path) -> list:
    return json.loads((repo / "manifest.json").read_text(encoding="utf-8"))


def test_one_zip_produces_one_version(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    zip_path = write_zip(repo, "1.0.0.0", b"payload")

    assert make_manifest.main([str(repo), "--changelog", "Initial release."]) == 0

    manifest = read_manifest(repo)
    assert isinstance(manifest, list) and len(manifest) == 1
    package = manifest[0]
    assert package["guid"] == "b29aba95-1ba7-4a01-aa64-bbf0bac84fc6"
    assert package["name"] == "Media Transcriber"

    versions = package["versions"]
    assert len(versions) == 1
    entry = versions[0]
    assert entry["version"] == "1.0.0.0"
    assert entry["changelog"] == "Initial release."
    assert entry["targetAbi"] == "10.11.0.0"
    assert entry["sourceUrl"] == "MediaTranscriber_1.0.0.0.zip"
    assert not entry["sourceUrl"].startswith("http")
    expected = hashlib.md5(zip_path.read_bytes()).hexdigest()
    assert entry["checksum"] == expected
    assert TIMESTAMP_RE.match(entry["timestamp"])


def test_versions_sorted_newest_first_as_integers(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    write_zip(repo, "1.0.9.0", b"nine")
    write_zip(repo, "1.0.10.0", b"ten")

    assert make_manifest.main([str(repo), "--changelog", "Newest."]) == 0

    versions = read_manifest(repo)[0]["versions"]
    assert [entry["version"] for entry in versions] == ["1.0.10.0", "1.0.9.0"]
    assert versions[0]["changelog"] == "Newest."
    assert versions[1]["changelog"] == "Version 1.0.9.0"


def test_rerun_keeps_existing_changelog_and_timestamp(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    write_zip(repo, "1.0.0.0", b"payload")

    assert make_manifest.main([str(repo), "--changelog", "First."]) == 0
    first = read_manifest(repo)[0]["versions"][0]

    assert make_manifest.main([str(repo), "--changelog", "Second."]) == 0
    second = read_manifest(repo)[0]["versions"][0]

    assert second["changelog"] == "First."
    assert second["timestamp"] == first["timestamp"]


def test_rebuilt_zip_updates_checksum(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    write_zip(repo, "1.0.0.0", b"first build")

    assert make_manifest.main([str(repo), "--changelog", "Initial."]) == 0
    first = read_manifest(repo)[0]["versions"][0]

    zip_path = write_zip(repo, "1.0.0.0", b"second build")
    assert make_manifest.main([str(repo)]) == 0
    second = read_manifest(repo)[0]["versions"][0]

    assert second["checksum"] == hashlib.md5(zip_path.read_bytes()).hexdigest()
    assert second["checksum"] != first["checksum"]
    assert second["changelog"] == "Initial."


def test_empty_dir_fails(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()

    assert make_manifest.main([str(repo)]) != 0
    assert not (repo / "manifest.json").exists()


def test_unrelated_files_are_ignored(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    write_zip(repo, "1.0.0.0", b"payload")
    (repo / "foo.zip").write_bytes(b"not ours")
    (repo / "manifest.json.tmp").write_text("junk", encoding="utf-8")

    assert make_manifest.main([str(repo), "--changelog", "Initial."]) == 0

    versions = read_manifest(repo)[0]["versions"]
    assert [entry["version"] for entry in versions] == ["1.0.0.0"]
