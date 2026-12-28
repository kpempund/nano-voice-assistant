# S9: Can the Docker parts run natively on Windows?

**Status: PASS**, except Wayu as ONNX, which was dropped ([result](#wayu-decided)). Run 2026-12-28 on the target machine: Ryzen 7 7735HS (AVX2, no AMX), RTX 4050 Laptop 6 GB, Windows 11. The scripts were throwaway and are not kept; what is worth reusing is below.

## Speech recognition: `typhoon-asr` (Rust, CPU)

[pongib/typhoon-asr-inference](https://github.com/pongib/typhoon-asr-inference) at `3b1d21c5219dcd9a8fc72ff7c6e854a09e2d0c1b` (version 0.1.2; crates.io still has 0.1.1), Apache-2.0. Its README says Windows is untested.

*Measured against the container while it ran on the GPU. Later the same day it moved to the CPU, where Typhoon takes 160–280 ms and PoopeyASR 50–70 ms (`services/asr/README.md`).*

| Question | Result |
|---|---|
| Builds on Windows (MSVC, Rust 1.97)? | Yes, unchanged: 161 crates, 1 min 22 s with LTO off |
| Same model as today? | Yes: `typhoon-asr-realtime.nemo` at our pinned revision, exported to 462 MB of safetensors |
| Same text as the GPU container? | **6 of 6** fixture phrases identical, including its misspelling "Callander" |
| Engine time, 1.8–3.8 s phrases | 1 thread 97–209 ms · 4 threads 36–86 ms · **8 threads 26–48 ms** |
| Its own server, one worker | 151–260 ms a request: each worker is single-threaded, so we write our own server on the library |
| Today's GPU container, same phrases, over its WebSocket | **65–89 ms** (two runs, median of 7 each). A first run gave 166–363 ms, right after other heavy work on the PC; do not use it |
| Memory | 953 MB for its server; no VRAM |

- `Model::load(dir)`, `model.transcribe(&samples)?.text`, `pool::init(threads)`.
- The library also runs PoopeyASR, with boost words (`typhoon_asr::poopey`).
- Against the GPU container the engine is only somewhat quicker, and the WebSocket is not in its figure. Compared the same way later: `services/asr-rs/README.md`.
- The fixtures are 24 kHz and synthetic. Resample to 16 kHz first. Real recordings are still to be compared.
- Export runs in the existing `infra-asr` image (it has torch): `engine/tools/export_weights.py <nemo> <out dir>`.

## Voice: Wayu as ONNX

| Question | Result |
|---|---|
| Exports with `KModelForONNX`, opset 17, dynamic length? | Yes. 5 of 5 sentences: same durations, waveform correlation 0.996–0.999 |
| Thai and English G2P on Windows without PyTorch? | Yes: token ids identical for 5 of 5, 30–77 ms a sentence |
| CPU, 4 or 8 threads | **Too slow:** 573–1,228 ms for 1.8–3.6 s of audio |
| DirectML | Needs the rewrite below, then 936–1,488 ms for 4 of 5 sentences. Not usable |
| CUDA (`onnxruntime-gpu` 1.32), a length it has seen | 73–180 ms |
| CUDA, **a new length** | 89–460 ms, most above 290 ms |
| Today's container | 116–185 ms on repeated sentences; 107–436 ms for real replies in its log |
| Size on disk | 1.9 GB of packages, against a 22.1 GB image |

- Every reply is a new length, so the "new length" row is the one that matters. It overlaps today's log but was not measured on the same sentences. It was measured before switching: see [below](#wayu-decided).
- `cudnn_conv_algo_search`: `EXHAUSTIVE` (the default) was best; `DEFAULT` was 2–4 times slower on repeats.
- `misaki[en]` pulls PyTorch in through `spacy-curated-transformers`. Install `misaki` without the extra, plus `num2words spacy phonemizer-fork espeakng-loader` and the `en_core_web_sm` wheel.
- DirectML rejects the three depthwise `ConvTranspose1d` "pool" layers. They equal zero-insertion plus a depthwise `Conv1d` with the flipped kernel (difference 2e-7). Those layers use weight norm, so run the layer once before copying `.weight`, or the copy holds stale values. CUDA does not need this.

## Wayu, decided

Same sentences, each length new, sent to both services (2026-12-28, medians; `services/wayu-tts/compare.py`):

| Engine | Windows | Container the same minute |
|---|---|---|
| ONNX on CUDA | 315–338 ms | 143–172 ms |
| PyTorch 2.6 cu124 on Windows | **181–188 ms** | 145–186 ms |

The limit was the container plus 50 ms. A warm-up over many lengths, `HEURISTIC` and `nc1d` did not save ONNX, so Nano runs the same PyTorch code as the container. It costs 5.1 GB on disk, is ready in 16–30 s, and sounds the same: five of five clips were identical byte for byte.

## Everything without Docker (2026-12-29)

| | |
|---|---|
| Memory, all services, Paxa voice | 2.1–2.2 GB |
| Start until Nano is ready | 10–14 s; 22 s with Wayu |
| Turn, median | 1.75 s (20 turns); Docker 2.45 s (40 other turns) |
| Agent killed | ready again after 9.5 s |
| LiveKit killed | the next turn works after 12 s |

- WebRTC sockets on a network address cannot reach `127.0.0.1` on Windows (error 10049), so LiveKit's sound port listens on the PC's addresses too.
- `os.replace` fails while another program reads the file: the session log retries.
- In `start` mode the agent refuses calls while the CPU is above 70 %. With one user that is never right, so it is off.

## The rest

- LiveKit 1.13.11, the version we run, has a `windows_amd64` zip.
- Tauri 2.13.1, global-shortcut 2.4.1 (needs Rust 1.94), single-instance 2.5.5, autostart 2.7.0. Global shortcuts use `RegisterHotKey`, so the key never reaches the app in front.
- Installed already: Rust 1.97, Visual Studio 2022, WebView2.
