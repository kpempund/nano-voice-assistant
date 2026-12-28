# wayu-tts

Local Thai TTS ([Wayu-Paxa-TTS-Edge](https://huggingface.co/wayu-ai/wayu-paxa-tts-edge), 82M parameters, Thai and English) for the agent's **Wayu** voice engine. It is off by default (about 1.7 GB of RAM): start it with `docker compose --env-file .env -f infra/docker-compose.yml up -d wayu-tts` from the repo root, then pick it on the Settings page and press **Save**.

The weights are **CC-BY-NC-4.0: non-commercial use only**. Paxa stays the default.

## API

`POST /v1/tts` with `{"text": "...", "voice": "f_young_warm"}` (text up to 1000 characters; `voice` is optional) returns mono PCM16 at 24 kHz. `GET /health` answers once the model is loaded.

## Voice

Pick the voice on the Settings page: one of the 12 on the model card. The other knobs are set on the `wayu-tts` service in `infra/docker-compose.yml`, then recreate it:

| Variable | Default | |
|---|---|---|
| `WAYU_VOICE` | `f_young_warm` | used when a request names no voice |
| `WAYU_SPEED` | `1.0` | above 1 is faster |
| `WAYU_PAUSE` | `0` | seconds between sentences inside one piece of text |
| `WAYU_SEED` | `0` | the same seed renders the same audio |

The model and the inference code are pinned to the revisions in `serve.py` and the `Dockerfile`; both were checked before first use (the weights are pickle files).

## Tests

```bash
uv run --no-project --with fastapi --with numpy --with httpx --with pytest pytest services/wayu-tts
```
