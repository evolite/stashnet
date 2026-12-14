# stashnet-ml

[stashnet-ml](https://github.com/evolite/stashnet-ml) is StashNet's own ML server. It runs the same models as Immich ML and answers the same API, as a plain program on Windows, macOS or Linux, without Docker. To install it, see [Installation without Docker](../getting-started/installation-no-docker.md).

## Why it was built

StashNet started on [Immich ML](https://github.com/immich-app/immich/tree/main/machine-learning), which still works best on Linux with Docker. Elsewhere it gets in the way:

- **No Docker needed.** Many people run Stash as a normal app on Windows or a Mac. Installing Docker (and WSL on Windows) just for the ML server is a big step.
- **More GPUs.** Immich ML in Docker can't use AMD or Intel GPUs on Windows, or a Mac's GPU. stashnet-ml uses DirectML on Windows (AMD, Intel and NVIDIA) and CoreML on Apple silicon.
- **Only what StashNet needs.** Immich ML serves many models for the Immich photo app. stashnet-ml ships only the ones StashNet uses: `buffalo_l` for performers, SigLIP for search and PP-OCRv5 for text reading. That's about 1 GB of model files, plus about 21 MB for PP-OCRv5.
- **Faster on a CPU.** On the same CPU it's about twice as fast as Immich ML for one call at a time, and as fast or faster with several at once. Text is about the same.

## Same API, same results

stashnet-ml answers Immich ML's API unchanged (`/ping` and `/predict`). StashNet, or any plugin written for Immich ML, only needs a different address. Other Immich ML models and tasks answer `422`.

It uses the model files Immich publishes, at pinned versions, and follows Immich ML's steps one by one. Its results match Immich ML closely, and Immich ML's own CPU and GPU builds differ by about as much. Your performer gallery, performer indexes and search index stay valid, and you can switch between the two servers at any time. The [parity notes](https://github.com/evolite/stashnet-ml/blob/master/docs/parity.md) show how to check on your own pictures.

## What's different

- **Where it runs:** Windows (DirectML), macOS (CoreML), Linux (CPU, or NVIDIA with `onnxruntime-gpu`). There's no ROCm build: on Linux with an AMD GPU, use Immich ML's ROCm image.
- **Models:** downloaded from Hugging Face on first use, each file checked against a pinned SHA-256. An existing Immich ML model folder can be used instead (`--models-dir`).
- **Memory:** unloads a model after 5 idle minutes, like Immich ML ([Memory when idle](performance.md#memory-when-idle)).
- **Network:** listens on this computer only, unless started with `--host`. No login, like Immich ML. It talks only to Hugging Face, and only for the first download. No telemetry.
- **Releases:** the Windows `.exe` has checksums, a software bill of materials and a GitHub Actions build attestation ([security notes](https://github.com/evolite/stashnet-ml/blob/master/SECURITY.md)).

It isn't affiliated with the Immich project. The `buffalo_l` model is for non-commercial use only. The SigLIP and PP-OCRv5 weights are Apache-2.0.
