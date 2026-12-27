# wayu-tts

Local Thai TTS ([Wayu-Paxa-TTS-Edge](https://huggingface.co/wayu-ai/wayu-paxa-tts-edge), 82M parameters, Thai and English) for the agent's **Wayu** voice engine. Pick it on the Settings page, then press **New session**.

The weights are **CC-BY-NC-4.0: non-commercial use only**. Paxa stays the default.

## API

`POST /v1/tts` with `{"text": "..."}` (up to 1000 characters) returns mono PCM16 at 24 kHz. `GET /health` answers once the model is loaded.

## Voice

Set on the `wayu-tts` service in `infra/docker-compose.yml`, then recreate it:

| Variable | Default | |
|---|---|---|
| `WAYU_VOICE` | `f_young_warm` | one of the 12 voices on the model card |
| `WAYU_SPEED` | `1.0` | above 1 is faster |
| `WAYU_PAUSE` | `0` | seconds between sentences inside one piece of text |
| `WAYU_SEED` | `0` | the same seed renders the same audio |

The model and the inference code are pinned to the revisions in `serve.py` and the `Dockerfile`; both were checked before first use (the weights are pickle files).

## Tests

```bash
uv run --no-project --with fastapi --with numpy --with httpx --with pytest pytest services/wayu-tts
```
