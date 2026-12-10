"""Tests for the Jellyfin plugin repository routes."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app


class FakeClient:
    async def health(self):
        return {"status": "ok"}


def make_app(tmp_path, client, **env):
    settings = load_settings({"DATA_DIR": str(tmp_path), **env})
    return create_app(settings=settings, client=client)


def write_manifest(repo: Path, source_urls) -> None:
    versions = [
        {
            "version": f"1.0.{index}.0",
            "changelog": "Initial release.",
            "targetAbi": "10.11.0.0",
            "sourceUrl": source_url,
            "checksum": "0" * 32,
            "timestamp": "2026-12-10T12:00:00Z",
        }
        for index, source_url in enumerate(source_urls)
    ]
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "manifest.json").write_text(
        json.dumps(
            [
                {
                    "guid": "b29aba95-1ba7-4a01-aa64-bbf0bac84fc6",
                    "name": "Media Transcriber",
                    "versions": versions,
                }
            ]
        ),
        encoding="utf-8",
    )


def test_not_configured_returns_404(tmp_path):
    app = make_app(tmp_path, FakeClient())
    with TestClient(app) as client:
        assert client.get("/jellyfin/manifest.json").status_code == 404
        assert client.get("/jellyfin/MediaTranscriber_1.0.0.0.zip").status_code == 404


def test_configured_without_manifest_returns_404(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    app = make_app(tmp_path, FakeClient(), PLUGIN_REPO_DIR=str(repo))
    with TestClient(app) as client:
        response = client.get("/jellyfin/manifest.json")
    assert response.status_code == 404
    assert "jellyfin-plugin/build.sh" in response.json()["detail"]


def test_relative_source_url_is_made_absolute(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "MediaTranscriber_1.0.0.0.zip").write_bytes(b"zip bytes")
    write_manifest(
        repo,
        [
            "MediaTranscriber_1.0.0.0.zip",
            "https://example.com/MediaTranscriber_0.9.0.0.zip",
        ],
    )
    app = make_app(tmp_path, FakeClient(), PLUGIN_REPO_DIR=str(repo))
    with TestClient(app) as client:
        response = client.get("/jellyfin/manifest.json")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"
    versions = response.json()[0]["versions"]
    assert (
        versions[0]["sourceUrl"]
        == "http://testserver/jellyfin/MediaTranscriber_1.0.0.0.zip"
    )
    assert (
        versions[1]["sourceUrl"]
        == "https://example.com/MediaTranscriber_0.9.0.0.zip"
    )


def test_configured_base_url_wins_over_request(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    write_manifest(repo, ["MediaTranscriber_1.0.0.0.zip"])
    app = make_app(
        tmp_path,
        FakeClient(),
        PLUGIN_REPO_DIR=str(repo),
        PLUGIN_REPO_BASE_URL="http://192.168.0.119:3562/",
    )
    with TestClient(app) as client:
        response = client.get("/jellyfin/manifest.json")

    assert response.status_code == 200
    assert (
        response.json()[0]["versions"][0]["sourceUrl"]
        == "http://192.168.0.119:3562/jellyfin/MediaTranscriber_1.0.0.0.zip"
    )


def test_zip_download_returns_exact_bytes(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    payload = b"PK\x03\x04 not really a zip"
    (repo / "MediaTranscriber_1.0.0.0.zip").write_bytes(payload)
    app = make_app(tmp_path, FakeClient(), PLUGIN_REPO_DIR=str(repo))
    with TestClient(app) as client:
        response = client.get("/jellyfin/MediaTranscriber_1.0.0.0.zip")

    assert response.status_code == 200
    assert response.content == payload
    assert response.headers["content-type"] == "application/zip"


@pytest.mark.parametrize(
    "name",
    [
        "manifest.json.tmp",
        "foo.txt",
        ".hidden.zip",
        "nope.zip",
    ],
)
def test_rejected_names_return_404(tmp_path, name):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "MediaTranscriber_1.0.0.0.zip").write_bytes(b"zip")
    (repo / "manifest.json.tmp").write_text("{}", encoding="utf-8")
    (repo / ".hidden.zip").write_bytes(b"hidden")
    app = make_app(tmp_path, FakeClient(), PLUGIN_REPO_DIR=str(repo))
    with TestClient(app) as client:
        response = client.get(f"/jellyfin/{name}")

    assert response.status_code == 404


def test_encoded_traversal_returns_404(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "MediaTranscriber_1.0.0.0.zip").write_bytes(b"zip")
    app = make_app(tmp_path, FakeClient(), PLUGIN_REPO_DIR=str(repo))
    with TestClient(app) as client:
        response = client.get("/jellyfin/..%2Fsecret.zip")

    assert response.status_code == 404


def test_symlink_outside_repo_returns_404(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    outside = tmp_path / "outside.zip"
    outside.write_bytes(b"outside")
    link = repo / "linked.zip"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not supported here")

    app = make_app(tmp_path, FakeClient(), PLUGIN_REPO_DIR=str(repo))
    with TestClient(app) as client:
        response = client.get("/jellyfin/linked.zip")

    assert response.status_code == 404


@pytest.mark.parametrize("content", ["{not json", '{"versions": []}'])
def test_invalid_manifest_returns_500(tmp_path, content):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "manifest.json").write_text(content, encoding="utf-8")
    app = make_app(tmp_path, FakeClient(), PLUGIN_REPO_DIR=str(repo))
    with TestClient(app) as client:
        response = client.get("/jellyfin/manifest.json")

    assert response.status_code == 500
    assert response.json()["detail"] == "plugin repository manifest is invalid"
