# stashnet-ml

[stashnet-ml](https://github.com/evolite/stashnet-ml) is StashNet's own ML server. It runs the models StashNet uses, the same as Immich ML, and answers the same API, but as a plain program on Windows, macOS or Linux, without Docker. To install it, see [Installation without Docker](../getting-started/installation-no-docker.md).

## Why it was built

StashNet started on [Immich ML](https://github.com/immich-app/immich/tree/main/machine-learning), and that still works best on Linux with Docker. Elsewhere it gets in the way:

- **No Docker needed.** Many people run Stash as a normal app on Windows or a Mac. Asking them to install Docker (and WSL on Windows) only for the ML server is a big step.
- **More GPUs.** Immich ML in Docker can't use AMD or Intel GPUs on Windows, or the GPU of a Mac. stashnet-ml uses DirectML on Windows (AMD, Intel and NVIDIA) and CoreML on Apple silicon.
- **Only what StashNet needs.** Immich ML serves many models for the Immich photo app. StashNet uses `buffalo_l` for faces and SigLIP for search, and PP-OCRv5 for text reading, so stashnet-ml ships only those: about 1 GB of model files, plus about 21 MB for PP-OCRv5 from 0.3.
- **Faster on a CPU.** On the same CPU it finds faces and reads pictures about twice as fast as Immich ML for one call at a time, and is as fast or faster with several calls at once. Text is about the same.

## Same API, same results

stashnet-ml answers Immich ML's API unchanged (`/ping` and `/predict`), so StashNet, or any plugin written for Immich ML, only needs a different address. Other Immich ML models and tasks answer `422`.

It uses the model files Immich publishes, at pinned versions, and follows Immich ML's steps one by one: finding faces, aligning them, resizing pictures and splitting text into tokens. Measured against Immich ML v3.4.2 on 185 pictures, 210 faces and 8 texts:

| | Against Immich ML on CPU | Against Immich ML on an AMD GPU |
|---|---|---|
| Face boxes | the same | the same |
| Face vectors (lowest cosine) | 0.999997 | 0.999993 |
| Picture and text vectors | the same | the same |

The OCR model (stashnet-ml 0.3 or later) gives the same text, boxes and scores as Immich ML v3.4.2 on 751 frames, tested on CPU.

Immich ML's own CPU and GPU builds differ from each other by as much. So your face gallery, face databases and search index stay valid, and you can switch between the two servers at any time without updating anything. stashnet-ml's [parity notes](https://github.com/evolite/stashnet-ml/blob/master/docs/parity.md) show how to check it on your own pictures.

## What's different

- **Where it runs:** Windows (DirectML), macOS (CoreML), Linux (CPU, or NVIDIA with `onnxruntime-gpu`). There's no ROCm build: on Linux with an AMD GPU, use Immich ML's ROCm image.
- **Models:** downloaded from Hugging Face the first time, and every file is checked against a pinned SHA-256. It can also use an existing Immich ML model folder (`--models-dir`).
- **Memory:** it unloads a model after 5 idle minutes, like Immich ML ([Memory when idle](performance.md#memory-when-idle)).
- **Network:** it listens on this computer only unless started with `--host`, has no login (like Immich ML), and talks to nothing but Hugging Face for the first download. No telemetry.
- **Releases:** the Windows `.exe` comes with checksums, a software bill of materials and a build attestation from GitHub Actions ([security notes](https://github.com/evolite/stashnet-ml/blob/master/SECURITY.md)).

It isn't affiliated with the Immich project. The `buffalo_l` face model is for non-commercial use only. The PP-OCRv5 weights are Apache-2.0.
