# Speech recognition service (`asr`)

GPU container with two Thai speech recognizers behind a small FastAPI WebSocket server,
`serve.py`. Settings → **Speech recognition** picks the one Nano uses.

| `model` | Weights | Notes |
|---|---|---|
| `typhoon` (default) | [`typhoon-ai/typhoon-asr-realtime`](https://huggingface.co/typhoon-ai/typhoon-asr-realtime), FastConformer-Transducer, 114M, CC-BY-4.0 | |
| `poopeyasr` | [`paxalabs/paxa-poopeyasr-50m`](https://huggingface.co/paxalabs/paxa-poopeyasr-50m), 50M, CC BY-SA 4.0 | takes boost words |

Paxa PoopeyASR by Paxa Labs is used under CC BY-SA 4.0.

## PoopeyASR access

The weights are gated. Once: accept the terms on the model page, make a Read token at
https://huggingface.co/settings/tokens, put it in `.env` as `HF_TOKEN` and start `asr`. The
weights stay in the `asr-models` volume, so the token can be removed afterwards. Without them
the service still starts with Typhoon alone, and choosing PoopeyASR fails with
`model_unavailable`.

Push-to-talk only needs the transcript after the button is released, so the server collects the
audio and transcribes the whole utterance in one pass. It sends no interim text.

## Protocol

`ws://localhost:8000/v1/realtime`, subprotocol `realtime`, bound to `127.0.0.1` only. The events
are a subset of the OpenAI Realtime transcription API:

| Client sends | Server answers |
|---|---|
| (connect) | `session.created` |
| `session.update` (`session.audio.input.transcription`: `{"model", "boost": [words]}`) | `session.updated` |
| `input_audio_buffer.append` (base64 PCM16, mono, 16 kHz) | nothing |
| `input_audio_buffer.commit` | `input_audio_buffer.committed`, then `conversation.item.input_audio_transcription.completed` |

Failures come back as `error` events. Audio under 100 ms returns an empty transcript. Several
connections may be open at once; the model transcribes one utterance at a time.

## Pins

| Component | Pin |
|---|---|
| Base image | `pytorch/pytorch:2.6.0-cuda12.4-cudnn9-devel` (Python 3.11.11, torch 2.6.0+cu124) |
| NeMo (`NVIDIA/NeMo`) | commit `907edfd` (installed editable with `.[asr]`) |
| Model revision | `2c58a30ba9a3bf92d095a5df91bec6996f04c3a1` (`MODEL_REVISION` in `serve.py`) |
| torchaudio | `2.6.0` from the cu124 index |

## Build and run

From the repo root (Docker Desktop with the WSL2 backend and NVIDIA GPU support):

```bash
docker compose --env-file .env -f infra/docker-compose.yml up -d --build asr
```

The model loads before the port opens, so `/health` answers only once the server can
transcribe. The first start downloads the model into the named volume `asr-models`
(`/models`); later starts reuse it. The container restarts with Docker
(`restart: unless-stopped`).

```bash
curl -s localhost:8000/health
# {"ok":true,"service":"asr","models":["typhoon","poopeyasr"]}
docker compose --env-file .env -f infra/docker-compose.yml logs -f asr   # one line per utterance
```

## Tests

The protocol tests use a stand-in for the model, so they need no GPU:

```bash
uv run --no-project --with fastapi --with numpy --with httpx --with pytest pytest services/asr
```

## Measured on an RTX 4050 Laptop (2026-12-27)

About 1 GB of VRAM. Time to transcribe one utterance: 51 ms for 2 s of audio, 74 ms for 20 s.
On the CPU (Ryzen 7 7735HS, 4 threads) the same clips took 0.15 s and 0.8 s.

## Build notes

- **Transient pip hash mismatch.** A NeMo build step once failed with
  `THESE PACKAGES DO NOT MATCH THE HASHES FROM THE REQUIREMENTS FILE` (a corrupted download).
  A plain retry succeeded.
- **Base image pull is large** (~6 GB compressed layers). Budget time for the first build.
- Docker Desktop must be running; the daemon is not started automatically.
