# PoopeyASR as a second ASR, and a Save button that applies at once

Approved in conversation on 2026-12-28.

## Intent

- Try Paxa PoopeyASR (https://paxalabs.com/models/paxa-poopeyasr) in Nano, chosen on the Settings page.
- A Save button on the Settings page whose changes are used at once, without a new session.

## Facts that shape it

- PoopeyASR is an open-weights model (50M parameters) that we run ourselves. It is not on the Paxa API.
- Package `paxa-poopeyasr` 0.3.0; weights `paxalabs/paxa-poopeyasr-50m`, revision
  `8663a4bceb31ca0c7993a786dd1ea7fbb418c220`, gated (accept terms once, Hugging Face token),
  CC BY-SA 4.0 (credit "Paxa PoopeyASR by Paxa Labs").
- It takes 16 kHz mono float32, writes Thai and lowercase English, numbers as words, and accepts a
  list of words to boost.

## Approaches

- **A, chosen:** load it in the existing `asr` container next to Typhoon; the agent names the model
  in `session.update`. Switching needs no restart. The two share one set of libraries.
- **B:** its own container, like `wayu-tts`. Isolated, but one more service, port and health check.

## Design

- **Settings:** `stt_provider` (`typhoon` default, `poopeyasr`) and `stt_boost` (list, at most 50 words
  of 50 characters; used by PoopeyASR only; words with digits are ignored by the model).
- **ASR service:** `session.update` carries `session.audio.input.transcription` = `{model, boost}`;
  without it the model is Typhoon. A PoopeyASR that fails to load (no token, no cache) leaves
  Typhoon working and answers `model_unavailable`.
- **Weights:** downloaded once into the `asr-models` volume. `HF_TOKEN` in `.env` is needed only
  when the volume is empty.
- **Save:** the Settings page keeps changes as a draft; Save writes them in one request and calls the
  agent RPC `apply_settings`. Microphone and speaker still apply as soon as they are chosen.
- **Apply:** the agent re-reads the settings and switches ASR, AI model, voice, particle and display
  name. The conversation is kept. While Nano is thinking or speaking the switch waits until that
  reply is over. With no agent connected, the saved settings are used on connect.

## Not doing

- Live text while speaking (PoopeyASR could stream; Nano transcribes on release).
- Paxa's cloud speech-to-text API.

## Left to the builder

Measure PoopeyASR against Typhoon on the audio fixtures, on GPU and CPU, and report the numbers.
