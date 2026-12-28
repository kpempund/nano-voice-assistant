"""ASR warm-up: the server keeps one model in memory, and loading another takes several seconds."""

from __future__ import annotations

import asyncio
import base64
import json

from websockets.asyncio.client import connect

_SAMPLE_RATE = 16000
_SILENCE_S = 0.5
_CHUNK_S = 0.1
_COMPLETED = "conversation.item.input_audio_transcription.completed"


def _silence_events() -> list[str]:
    chunk = base64.b64encode(bytes(int(_SAMPLE_RATE * _CHUNK_S) * 2)).decode("ascii")
    event = json.dumps({"type": "input_audio_buffer.append", "audio": chunk})
    return [event] * round(_SILENCE_S / _CHUNK_S)


async def warm_asr(
    ws_url: str, model: str, *, open_timeout_s: float = 120.0, ready_timeout_s: float = 120.0,
    retry_delay_s: float = 1.0,
) -> tuple[bool, str]:
    """Have the ASR load `model`, retrying a refused connection for up to `open_timeout_s`."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + open_timeout_s
    while True:
        try:
            return await _warm_once(ws_url, model, max(deadline - loop.time(), 0.1), ready_timeout_s)
        except OSError as exc:  # nothing is listening yet
            if loop.time() + retry_delay_s >= deadline:
                return False, f"{type(exc).__name__}: {exc}"[:200]
            await asyncio.sleep(retry_delay_s)


async def _warm_once(
    ws_url: str, model: str, open_timeout_s: float, ready_timeout_s: float
) -> tuple[bool, str]:
    """Run one silent utterance through the ASR so the first real turn does not pay the cold start.

    Ready only after the full round trip: the server answers the commit with a completed
    transcript once its model is loaded and has processed the audio.
    """
    try:
        async with connect(
            ws_url, subprotocols=["realtime"], open_timeout=open_timeout_s, ping_interval=None,
        ) as ws:
            first = json.loads(await asyncio.wait_for(ws.recv(), ready_timeout_s))
            if first.get("type") == "error":
                return False, str(first.get("error", {}).get("message", "error"))[:200]
            await ws.send(
                json.dumps(
                    {
                        "type": "session.update",
                        "session": {
                            "type": "transcription",
                            "audio": {
                                "input": {
                                    "format": {"type": "audio/pcm", "rate": _SAMPLE_RATE},
                                    "transcription": {"model": model},
                                }
                            },
                        },
                    }
                )
            )
            for event in _silence_events():
                await ws.send(event)
            await ws.send(json.dumps({"type": "input_audio_buffer.commit"}))
            async with asyncio.timeout(ready_timeout_s):
                async for raw in ws:
                    event = json.loads(raw)
                    if event.get("type") == "error":
                        return False, str(event.get("error", {}).get("message", "error"))[:200]
                    if event.get("type") == _COMPLETED:
                        return True, "ready"
            return False, "closed before the warm-up transcript"
    except TimeoutError:
        return False, f"no warm-up transcript within {ready_timeout_s:.0f}s"
    except OSError:
        raise
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"[:200]
