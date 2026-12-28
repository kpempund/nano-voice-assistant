"""Compare two speech recognition servers on the same recordings: text and time.

    uv run --no-project --with numpy --with websockets python services/asr-rs/compare.py <folder of wav> \
        --a ws://127.0.0.1:8000/v1/realtime --b ws://127.0.0.1:8010/v1/realtime --model poopeyasr
"""

import argparse
import base64
import json
import sys
import time
import wave
from pathlib import Path
from statistics import median

import numpy as np
from websockets.sync.client import connect

RATE = 16_000


def read(path: Path) -> bytes:
    """Mono PCM16 at 16 kHz."""
    with wave.open(str(path)) as w:
        channels, rate = w.getnchannels(), w.getframerate()
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32)
    samples = samples.reshape(-1, channels).mean(axis=1)
    if rate != RATE:
        at = np.arange(int(len(samples) * RATE / rate)) * rate / RATE
        samples = np.interp(at, np.arange(len(samples)), samples)
    return samples.astype("<i2").tobytes()


def ask(url: str, pcm: bytes, transcription: dict) -> tuple[str, float]:
    """The transcript, and the time from letting go of the key until it is there, in ms."""
    with connect(url, subprotocols=["realtime"], max_size=None) as ws:
        ws.recv()
        ws.send(json.dumps({"type": "session.update", "session": {"audio": {"input": {
            "format": {"type": "audio/pcm", "rate": RATE}, "transcription": transcription}}}}))
        reply = json.loads(ws.recv())
        if reply["type"] == "error":
            raise SystemExit(f"{url}: {reply['error']}")
        step = RATE * 2 // 5  # 200 ms, as the agent sends it
        for i in range(0, len(pcm), step):
            audio = base64.b64encode(pcm[i : i + step]).decode()
            ws.send(json.dumps({"type": "input_audio_buffer.append", "audio": audio}))
        started = time.perf_counter()
        ws.send(json.dumps({"type": "input_audio_buffer.commit"}))
        ws.recv()
        done = json.loads(ws.recv())
        return done.get("transcript", str(done.get("error"))), (time.perf_counter() - started) * 1000


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--a", default="ws://127.0.0.1:8000/v1/realtime")
    parser.add_argument("--b", default="ws://127.0.0.1:8010/v1/realtime")
    parser.add_argument("--model", default="typhoon")
    parser.add_argument("--boost", nargs="*", default=[])
    args = parser.parse_args()

    transcription = {"model": args.model, "boost": args.boost}
    files = sorted(args.folder.glob("*.wav"))
    for url in (args.a, args.b):  # loads the model and warms it up
        ask(url, read(files[0]), transcription)

    times: dict[str, list[float]] = {args.a: [], args.b: []}
    same = 0
    for path in files:
        pcm, texts, medians = read(path), [], []
        runs = {url: [] for url in times}
        for _ in range(3):
            for url in times:  # in turn, never at the same time
                runs[url].append(ask(url, pcm, transcription))
        for url, results in runs.items():
            texts.append(results[0][0])
            times[url] += [ms for _, ms in results]
            medians.append(median(ms for _, ms in results))
        same += texts[0] == texts[1]
        print(f"{path.stem} ({len(pcm) / 2 / RATE:.1f} s): {medians[0]:.0f} ms, {medians[1]:.0f} ms")
        print(f"  {texts[0]}" if texts[0] == texts[1] else f"  DIFFERENT\n  a: {texts[0]}\n  b: {texts[1]}")
    print(f"same text: {same} of {len(files)}")
    print(f"median: a {median(times[args.a]):.0f} ms, b {median(times[args.b]):.0f} ms")


if __name__ == "__main__":
    main()
