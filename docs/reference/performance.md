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

- **CPU only works.** A GPU reads faces about 10× faster, which you mostly notice on the first update. Identify takes a second or two on CPU, a third of a second on GPU, where decoding the frames is most of it.
- **Workers:** more than 2–3 on 4 cores only makes each frame wait longer; 8 cores gain from 4. The default, half the CPU cores, suits most machines.
- **Memory:** about 0.5–1 GB with `buffalo_l` loaded.
- **Slower CPUs:** NAS processors (Ryzen V1500B, Intel Celeron) manage about half these numbers, around 3 seconds per identify, and Stash decodes video on the same machine.

---

## Face gallery update

An update reads each performer's profile picture, up to 8 scenes (5 frames each) and up to 12 images: about 50 frames per performer, more when their images are clips. On 4 CPU cores that is about 7 seconds of face reading per performer plus decoding, so a first update of a few thousand performers takes hours. On a GPU it takes minutes.

Later updates only read what's new. An interrupted update carries on where it stopped: failed items are retried and nothing already learned is read again.

## Search index

**Update:** Immich ML reads about 80,000 pictures in a quarter of an hour on a GPU. On a large library most of a first update is ffmpeg decoding frames of every marker and clip, which can take hours; scenes with a scrubber sprite need no decoding (see [Your Stash library](../getting-started/stash-library.md)). Later updates only read what's new or changed.

**Search:** every picture in the index is compared on the CPU, in Stash's plugin process, using about 200 MB of memory however big the index is. The GPU isn't involved beyond turning the query text into a vector, which takes a fraction of a second.

- **Time:** with the index in the file cache, about 0.8 seconds per million pictures on 4 cores and 1.8 on 1 (desktop CPU). 5 million pictures take about 4 seconds.
- **Cores:** it uses up to 4 of the **Workers** cores. More doesn't help, since the search waits on memory.

## Duplicate clips

*Update search index* ends by reading what the `duplicates` mode needs: the first 10 seconds of each new or changed look-alike clip (about 1.75 seconds of work per clip), and 2 seconds at two points further in for pairs that open alike. The first time takes about a quarter of an hour for 4,000 look-alike clips; after that only new clips are read.

A `duplicates` call then only compares saved fingerprints: about 7 seconds for 13,000 clips and 59,000 look-alike pairs. Scenes and markers are only read once a plugin asks to compare them. On 795 scenes, a scenes-against-scenes call compares 129,521 look-alike pairs in about 16 seconds once their openings are saved; the first one also checked 414 pairs further in, about 2 minutes. See [Duplicates](../features/duplicate-clips.md).
