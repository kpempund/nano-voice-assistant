# nano-asr

The speech recognition service as one Windows program, without Docker or Python. It runs Typhoon and
PoopeyASR on the CPU with [`typhoon-asr`](https://github.com/pongib/typhoon-asr-inference) (Apache-2.0,
pinned in `Cargo.toml`) and speaks the same protocol as [`services/asr`](../asr/README.md), which
describes the models, their licences, the events and why the CPU is used.

```powershell
services\asr-rs\export-model.ps1            # once: puts the models in data\models
cargo build --release --manifest-path services/asr-rs/Cargo.toml
services\asr-rs\target\release\nano-asr.exe --models data\models
```

`infra/setup-native.ps1` does the first two, and the desktop app starts the program itself.

- It listens on `127.0.0.1` only; `--port` changes the port (8000).
- One model is in memory at a time, the one asked for last. `.last-model` in the models folder keeps
  the choice, and that model loads before the port opens.
- The export needs Docker once: it converts the weights in the volume of the `asr` container. PoopeyASR
  is exported only if it is in there.

## Compared with the container (2026-12-28, Ryzen 7 7735HS)

`compare.py <folder of wav files> --model typhoon` sends the same speech to both, 21 clips of 1 to 39 s.

| Model | Same text | Container, median | `nano-asr`, median |
|---|---|---|---|
| `typhoon` | 20 of 21; the 39 s clip differs in spaces only | 214 ms | 34 ms |
| `poopeyasr` | 21 of 21, and 7 of 7 with boost words | 62 ms | 23 ms |

With 4 or 12 busy cores the medians stay at 25 to 32 ms. It uses about 445 MB with Typhoon loaded or
after both were used; the container uses 1.8 GB. A model loads in 0.2 to 0.6 s.

## Tests

`cargo test --manifest-path services/asr-rs/Cargo.toml`; the protocol tests use a stand-in for the model.
