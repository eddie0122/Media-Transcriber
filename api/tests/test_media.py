"""Tests for ffprobe/ffmpeg helpers using real ffmpeg on tiny files."""

from __future__ import annotations

import shutil
import subprocess

import pytest

from app.media import MediaError, extract_audio, probe

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")

pytestmark = pytest.mark.skipif(
    FFMPEG is None or FFPROBE is None, reason="ffmpeg/ffprobe not installed"
)


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True)


@pytest.fixture(scope="module")
def audio_file(tmp_path_factory):
    path = tmp_path_factory.mktemp("media") / "clip.m4a"
    run(
        [
            FFMPEG,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2",
            "-t",
            "2",
            str(path),
        ]
    )
    return path


@pytest.fixture(scope="module")
def video_only_file(tmp_path_factory):
    path = tmp_path_factory.mktemp("media") / "video_only.mp4"
    run(
        [
            FFMPEG,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=1:size=64x64:rate=10",
            "-an",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ]
    )
    return path


async def test_probe_audio_file(audio_file):
    info = await probe(audio_file)
    assert info["has_audio"] is True
    assert info["duration"] == pytest.approx(2.0, abs=0.15)


async def test_probe_video_only_file(video_only_file):
    info = await probe(video_only_file)
    assert info["has_audio"] is False


async def test_probe_invalid_media_raises(tmp_path):
    fake = tmp_path / "broken.mp4"
    fake.write_text("this is definitely not media")
    with pytest.raises(MediaError):
        await probe(fake)


async def test_extract_audio_mono_16khz(audio_file, tmp_path):
    dst = tmp_path / "audio.wav"
    await extract_audio(audio_file, dst)
    assert dst.exists() and dst.stat().st_size > 0

    completed = subprocess.run(
        [
            FFPROBE,
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=channels,sample_rate",
            "-of",
            "default=noprint_wrappers=1",
            str(dst),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    values = dict(
        line.split("=", 1) for line in completed.stdout.strip().splitlines()
    )
    assert values["channels"] == "1"
    assert values["sample_rate"] == "16000"


async def test_extract_audio_missing_source_raises(tmp_path):
    with pytest.raises(MediaError):
        await extract_audio(tmp_path / "nope.mp4", tmp_path / "out.wav")
