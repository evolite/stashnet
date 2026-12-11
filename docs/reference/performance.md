# Performance

How fast StashNet is on a GPU and on CPU only. Use it to pick the Immich ML image tag and **Workers**, and to know how long a first update takes.

## Measurements

Immich ML v3.4 with `buffalo_l`. CPU: AMD Ryzen 7 3700X (8 cores, 16 threads), running the `release` image limited to 4 or 8 cores. GPU: AMD Radeon RX 9070 XT (16 GB), running `release-rocm`.

- **Update face gallery:** 56 frames from real scenes, 1280 pixels wide like the frames StashNet sends, with 1–4 workers.
- **Identify:** what clicking identify does, end to end on 15 real scenes: the picture on screen plus 7 keyframes of the clip, decoded by ffmpeg 7 at a time on the same cores as Immich ML.

| Setup | Update face gallery, frames per second (1 / 2 / 3 / 4 workers) | Identify, typical (slowest) |
|---|---|---|
| Ryzen 7 3700X, 4 cores | 4.5 / 7.1 / **7.7** / 7.2 | 1.6 s (2.1 s) |
| Ryzen 7 3700X, 8 cores | 4.5 / 7.1 / 9.2 / **11.2** | 1.0 s (1.4 s) |
| Radeon RX 9070 XT | 43 / – / **74** / – | 0.3 s (0.5 s) |

- **CPU only works.** A GPU reads faces about 10× faster, but you mostly notice it on the first update; identifying takes a second or two instead of a third of one. On a GPU, decoding the frames is most of an identify.
- **Workers:** on 4 cores, 2–3 workers is the most you get; more only makes each frame wait longer. With 8 cores, 4 workers helps. The default, half the CPU cores (2 on 4 cores, 4 on 8), suits most machines.
- **Memory:** about 0.5–1 GB with `buffalo_l` loaded.
- **Slower CPUs:** NAS processors such as the Ryzen V1500B or Intel Celeron are slower per core than a desktop CPU, so expect roughly half these numbers: about 3 seconds per identify. Stash also decodes the video frames on the same machine.

---

## How long a face gallery update takes

An update reads each performer's profile picture, up to 8 scenes (5 frames each) and up to 12 images: about 50 frames per performer, more when their images are clips. On 4 CPU cores that is about 7 seconds of face reading per performer, plus decoding the frames, so a first update of a few thousand performers takes hours. On a GPU it takes minutes.

Later updates only read what's new, so they're quick. If an update stops halfway, the next one carries on: items that failed are retried and what was learned isn't read again.

## How long a search index update takes

Immich ML reads about 80,000 pictures in a quarter of an hour on a GPU. On a large library most of a first update is ffmpeg decoding frames of every marker and clip, which can take hours; scenes with a scrubber sprite need no decoding. See [Your Stash library](../getting-started/stash-library.md). Later updates only read what's new or changed.

A search compares every picture in the index, using up to 4 of the **Workers** cores (half your cores by default) and about 200 MB of memory however big the index is. With the index in the file cache, that takes about 0.8 seconds per million pictures on 4 cores and 1.8 seconds on 1 (measured on a desktop CPU), so 5 million pictures take about 4 seconds. More than 4 cores doesn't help: the search waits on memory. The comparison runs on the CPU in Stash's plugin process; Immich ML and its GPU only turn the query text into a vector, which takes a fraction of a second. The GPU speeds up updates, not searches.

## Duplicate clips

*Update search index* ends by reading what the `duplicates` mode needs: the first 10 seconds of each new or changed look-alike clip (about 1.75 seconds of work per clip), and 2 seconds at two points further in for pairs that open alike. The first time, that's about a quarter of an hour for 4,000 look-alike clips; after that only new clips are read. A `duplicates` call then only compares saved fingerprints: about 7 seconds for 13,000 clips and 59,000 look-alike pairs. Scenes and markers are only read once a plugin asks to compare them. On 795 scenes, a scenes-against-scenes call compares 129,521 look-alike pairs in about 16 seconds once their openings are saved; the first one also checked 414 pairs further in, about 2 minutes. See [Duplicates](../features/duplicate-clips.md).
