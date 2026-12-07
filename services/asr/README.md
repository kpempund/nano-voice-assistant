# Typhoon streaming ASR service (`asr`)

GPU container running the upstream Typhoon streaming ASR server
(`typhoon-asr-streaming-115m`, FastAPI WebSocket, OpenAI-Realtime-style events).

## Pins

| Component | Pin |
|---|---|
| Base image | `pytorch/pytorch:2.6.0-cuda12.4-cudnn9-devel` (Python 3.11.11, torch 2.6.0+cu124) |
| NeMo (`NVIDIA/NeMo`) | commit `907edfd` (installed editable with `.[asr]`) |
| Typhoon (`warit-s/typhoon-asr-streaming`) | commit `96d786b3c7414a265e641e968485a81ce3d58188` |
| torchaudio | `2.6.0` from the cu124 index |

No packages were added beyond the Dockerfile in the plan: the server started and
transcribed without any missing import. (Upstream `requirements.txt` also lists
`datasets`, `kenlm`, `gradio`, `livekit-agents`; they are demo/eval-only and not needed
by `server/realtime_asr_server.py`.)

## Build and run

From the repo root (Docker Desktop with the WSL2 backend and NVIDIA GPU support):

```bash
docker compose -f infra/docker-compose.yml up -d --build asr
```

The model is downloaded into the named volume `asr-models` (`/models`) on the first
connection, not at build time, so the first transcription takes longer. Later
container restarts reuse the volume.

## Health check and GPU

```bash
curl -s localhost:8000/health
# {"ok":true,"service":"typhoon-asr-realtime"}
docker compose -f infra/docker-compose.yml exec asr nvidia-smi
docker compose -f infra/docker-compose.yml logs -f asr
```

The endpoint is `ws://localhost:8000/v1/realtime` with subprotocol `realtime`, bound to
`127.0.0.1` only. The upstream server does not reset on `commit` (use one WebSocket
connection per utterance) and serves one active stream per worker; a second concurrent
connection gets error `server_busy`.

## Build problems and notes

- **Transient pip hash mismatch.** The first full build failed in the NeMo step with
  `THESE PACKAGES DO NOT MATCH THE HASHES FROM THE REQUIREMENTS FILE` for one
  download (a corrupted transfer on a flaky connection; an earlier base-image pull
  had also stalled). A plain retry of the same build succeeded with no changes. If it
  recurs, just re-run `up -d --build asr`.
- **Base image pull is large** (~6 GB compressed layers; the built image is ~8.6 GB of
  content, ~24.5 GB reported disk usage in Docker Desktop). Budget time for the first build.
- **Model load blocks the server's event loop.** On the first WebSocket connection the
  server downloads/loads the model synchronously, so no frames (including WebSocket
  pings) are answered meanwhile. Clients must tolerate this: connect with
  `ping_interval=None` (python `websockets`) and a long open/first-message timeout.
  A client that gives up mid-load makes the server log a harmless
  `WebSocketDisconnected` traceback.
- Docker Desktop must be running; the daemon is not started automatically.
