# Performance

How fast Immich ML reads faces, on a GPU and on CPU only. Use it to pick the image tag and **Rebuild workers**, and to know how long a first rebuild takes.

## Measurements

56 frames from real scenes, 1280 pixels wide like the frames StashNet sends, `buffalo_l` detection and recognition in one request. Immich ML v3.4 on an AMD Ryzen 7 3700X; the CPU runs used the `release` image limited with `--cpus`.

| Image | CPU cores | Workers | Frames per second | Time per frame |
|---|---|---|---|---|
| `release` (CPU) | 4 | 1 | 4.5 | 0.24 s |
| `release` (CPU) | 4 | 2 | 7.1 | 0.29 s |
| `release` (CPU) | 4 | 3 | **7.7** | 0.39 s |
| `release` (CPU) | 4 | 4 | 7.2 | 0.54 s |
| `release` (CPU) | 8 | 3 | 9.2 | 0.33 s |
| `release` (CPU) | 8 | 4 | **11.2** | 0.35 s |
| `release-rocm` (AMD GPU) | | 1 | 43 | 0.02 s |
| `release-rocm` (AMD GPU) | | 3 | **74** | 0.04 s |

- **CPU only works.** A GPU is about 10× faster, but you only notice it on the first rebuild.
- **Workers:** on 4 cores, 2–3 workers is the most you get; more only makes each frame wait longer. With 8 cores, 4 workers helps. The default, `3`, suits most machines.
- **Memory:** about 0.5–1 GB with `buffalo_l` loaded.
- **Slower CPUs:** NAS processors such as the Ryzen V1500B or Intel Celeron are slower per core than a desktop CPU, so expect roughly half these numbers. Stash also decodes the video frames on the same machine.

---

## How long a rebuild takes

A rebuild reads each performer's profile picture, up to 8 scenes (4 frames each) and up to 12 images: at most about 45 frames per performer. On 4 CPU cores that is at most about 6 seconds of face reading per performer, plus decoding the frames, so a first rebuild of a few thousand performers takes hours. On a GPU it takes minutes.

Later rebuilds only read what's new, so they're quick. If a rebuild stops halfway, the next one carries on: items that failed are retried and what was learned isn't read again.

## Identifying

Identifying sends the picture on screen plus 7 keyframes of the clip, decoded by ffmpeg in Stash, 7 at a time. Measured end to end on 15 real scenes, with Immich ML and ffmpeg sharing the same cores:

| Setup | Typical | Slowest |
|---|---|---|
| CPU, 4 cores | 1.6 s | 2.1 s |
| CPU, 8 cores | 1.0 s | 1.4 s |
| AMD GPU | 0.3 s | 0.5 s |

On a GPU, decoding the frames is most of the time; on CPU only, reading the faces is. On a NAS CPU, expect about 3 seconds.
