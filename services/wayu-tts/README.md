# wayu-tts

Local Thai TTS ([Wayu-Paxa-TTS-Edge](https://huggingface.co/wayu-ai/wayu-paxa-tts-edge), 82M parameters, Thai and English) for the agent's **Wayu** voice engine. Install it with `infra\setup-native.ps1 -LocalVoice`, then pick it on the Settings page and press **Save**: the desktop app starts it, and stops it when you go back to Paxa. It needs an NVIDIA GPU (about 0.7 GB of its memory), about 2 GB of RAM and 5.5 GB on disk.

In Docker you start it yourself: `docker compose --env-file .env -f infra/docker-compose.yml up -d wayu-tts`.

The weights are **CC-BY-NC-4.0: non-commercial use only**. Paxa stays the default.

## API

`POST /v1/tts` with `{"text": "...", "voice": "f_young_warm"}` (text up to 1000 characters; `voice` is optional) returns mono PCM16 at 24 kHz. `GET /health` answers once the model is loaded.

## Voice

Pick the voice on the Settings page: one of the 12 on the model card. The other knobs are set in `desktop/src-tauri/src/services.rs` (for Docker, on the service in `infra/docker-compose.yml`):

| Variable | Default | |
|---|---|---|
| `WAYU_VOICE` | `f_young_warm` | used when a request names no voice |
| `WAYU_SPEED` | `1.0` | above 1 is faster |
| `WAYU_PAUSE` | `0` | seconds between sentences inside one piece of text |
| `WAYU_SEED` | `0` | the same seed renders the same audio |

The model and the inference code are pinned to the revisions in `serve.py`, `uv.lock` and the `Dockerfile`; both were checked before first use (the weights are pickle files).

## Tests

```bash
uv run --no-project --with fastapi --with numpy --with httpx --with pytest pytest services/wayu-tts
```
