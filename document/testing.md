# Testing

[← Back to README](../README.md)

## Test suites

```bash
make test      # inference and API pytest suites (creates the venvs if missing)
```

Currently 15 passed and 1 skipped in `inference/` and 98 passed in `api/`.
`make test` also runs the `.env` loader and `boot.sh` shell tests and the 6
plugin repository manifest tests. No model is needed.

The real-model smoke test runs the first 60 s of the sample through the actual
MLX model:

```bash
cd inference
RUN_MODEL_TESTS=1 .venv/bin/python -m pytest -q tests/test_model_smoke.py
```

The end-to-end check needs both services: run `./transcribe.sh` once (it leaves
them running) or start them by hand with `make inference` + `make up`. It
writes `out/meeting_korean.{json,txt,srt,vtt}`:

```bash
make e2e       # scripts/e2e.sh media/meeting_korean.mp4 ko
```

Character error rate against the video's embedded subtitle track:

```bash
ffmpeg -v error -i media/meeting_korean.mp4 -map 0:s:0 -f srt - > out/reference.srt
python3 scripts/cer.py out/reference.srt out/meeting_korean.txt
```

## Measured results

Measured on a Mac mini M4 (16 GB) with OrbStack, the native MLX `bf16` model and
the Docker API, on `media/meeting_korean.mp4` (Korean meeting, 718.9 s):

| Run                        | Language | Inference processing | Wall time | Real-time factor |
| -------------------------- | -------- | -------------------- | --------- | ---------------- |
| `make e2e` (first run)     | `ko`     | 31.0 s               | 34 s      | 23.18x           |
| `make e2e` (repeat)        | `ko`     | 51.1 s               | 53 s      | 14.08x           |
| `scripts/e2e.sh ... auto`  | `auto`   | 51.4 s               | 54 s      | 13.98x           |

Real-time factor is media duration / inference processing time, so higher is
faster. Timings vary with system load; the first run was the fastest observed.
The `auto` run also returned Korean text; the API reports `language: null` for
auto jobs.

Character error rate against the video's embedded (machine-generated, noisy)
Korean subtitle track, computed with `scripts/cer.py`:

- explicit `ko`: **8.33%** (reference 3254 chars, hypothesis 3212 chars)
- `auto`: **8.21%** (same reference)

The reference subtitles themselves contain errors, so treat CER as indicative
only. The generated SRT has 172 cues, at most 42 characters per cue, with
non-overlapping, increasing timestamps. First 10 cues of the `ko` run:

```srt
1
00:00:01,600 --> 00:00:03,760
자 의석을 정돈해 주시기 바랍니다.

2
00:00:04,720 --> 00:00:05,440
서원됐죠?

3
00:00:08,560 --> 00:00:14,320
서원이 되었으므로 제 사백일회 국회 임시회 제 일차 기획재정위원회를

4
00:00:14,480 --> 00:00:15,280
개회하겠습니다.

5
00:00:19,840 --> 00:00:22,240
보고 사항은 회의록에 게재토록 하겠습니다.

6
00:00:22,240 --> 00:00:26,400
오늘 소위원회에서 의결한 법률안을 심사하여 의결하도록 하겠습니다.

7
00:00:27,360 --> 00:00:33,200
참고로 추경호 부총리겸 기획재정부 장관은 정부 대외경제장관회의

8
00:00:33,200 --> 00:00:34,240
주재를 사유로

9
00:00:34,760 --> 00:00:40,600
최상대 이차관은 조달정책 심의 주제를 사유로 각각 오늘 회의에

10
00:00:40,760 --> 00:00:46,680
참석 출석이 어렵다는 요청이 있어서 위원장이 간사와 협의하여 양해하였다는
```
