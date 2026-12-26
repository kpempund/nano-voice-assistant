"""Load the ASR model, then serve.

The upstream server loads the model inside the first WebSocket request, which blocks its event
loop for tens of seconds while `/health` has already reported ok. Loading here, before the port
opens, means a server that accepts connections is ready to transcribe.
"""

import logging
import time

import numpy as np
import uvicorn

from server.asr_runtime import load_engine
from server.realtime_asr_server import DEFAULT_LATENCY_MS, DEFAULT_MODEL, app

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("asr.preload")
log.setLevel(logging.INFO)


def preload() -> None:
    started = time.monotonic()
    engine, streaming_session_cls, _ = load_engine()
    session = streaming_session_cls(
        engine=engine, model_key=DEFAULT_MODEL, latency_ms=DEFAULT_LATENCY_MS,
        steering=False, terms_text="", alpha=1.0,
    )
    session.add_audio(16000, np.zeros(32000, dtype=np.float32))
    session.finalize()
    print(f"asr preload: model ready in {time.monotonic() - started:.1f}s", flush=True)


if __name__ == "__main__":
    try:
        preload()
    except Exception:  # still serve: the upstream lazy load retries on the first connection
        log.exception("asr preload failed; falling back to loading on first connection")
    uvicorn.run(app, host="0.0.0.0", port=8000)
