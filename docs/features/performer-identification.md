# Performer Identification

StashNet looks at the faces in an image, a video frame or a whole scene, and suggests which performers they are. It compares each face with everyone in its people database: your performers, plus StashDB and FansDB performers if you've turned on [external sources](external-sources.md).

## Prerequisites

- Immich ML running and reachable. See [Installation](../getting-started/installation.md).
- A face gallery: run **Tasks → StashNet: Update face gallery** at least once.
- A plugin that asks StashNet, such as [StashGifs](https://github.com/evolite/stashgifs). StashNet itself has no buttons; other plugins call its [API](../developers/plugin-api.md).

---

## How it works

1. **A plugin asks.** It sends the frame on screen, a scene or image, or both.
2. **Frames are read.** For a video, StashNet reads 8 frames. With a moment given (`at`, or `?t=` in a link), they're spread over the 12 seconds around it; otherwise over the whole scene, or the part being played.
3. **Faces are found.** Immich ML finds every face in every frame and turns each into a 512-number vector with the `buffalo_l` model.
4. **Each face on screen gets its own track.** StashNet follows every face in the frame on screen through the other frames: in each one, it takes the face most like it, if they're similar enough (0.4) to be the same person. Someone else in the clip stays out of that track.
5. **People are scored.** Each person's score is how close their average face is to the track's faces, averaged over the frames. The frame on screen counts double.
6. **Suggestions come back.** Every face on screen gets up to 3 people scoring at least the match threshold, best first, with its box in the frame.

---

## What can be identified

- **The frame on screen:** a JPEG you send as `image`. The faces get boxes.
- **A scene:** a scene ID, or a Stash link such as `http://localhost:9999/scenes/123?t=312`.
- **An image or clip in Stash:** an image ID or link. Still images are read from their file; clips like scenes.
- **Both:** the frame on screen plus its scene. This gives the best results: the faces you're looking at, steadied by the frames around them.

With no face in the frame on screen, the faces from the whole clip are pooled into one list, without a box.

---

## Your performers and new people

Every suggestion says whether the person is already in your Stash:

- **`local: true`**: one of your performers, with their Stash ID.
- **`local: false`**: someone from an external source who isn't in your Stash yet. The suggestion carries their StashDB or FansDB ID, name and profile picture link, so a plugin can offer to create them. StashGifs does.

The same person is only suggested once, even when they're in your Stash and on both sites. StashNet joins them by Stash ID when your performer is linked to StashDB or FansDB, otherwise by name or alias when their faces also agree.

Performers already on the item can be left out with `exclude_ids`, so a plugin only gets suggestions for who's missing.

---

## Performance

- **Speed:** the frames of a clip are decoded together and sent to Immich at once. With a GPU and a 16-core CPU, a 4K scene takes about 0.6 seconds.
- **Accuracy:** with 8 frames at the default threshold, the right performer is suggested 83% of the time. See [Accuracy](../reference/accuracy.md) for more measurements.

### What it needs

| | Size | |
|---|---|---|
| Immich ML image | CPU 0.3 GB, OpenVINO 0.7 GB, CUDA 2.8 GB, ROCm 7.8 GB | Download size; GPU images are several times larger once unpacked (ROCm: 23 GB). |
| Face model (`buffalo_l`) | 0.6 GB | Downloaded once into Immich's cache. |
| Face gallery | about 1 KB per face | 5 MB for 1,130 performers with 4,475 faces. |
| People index | about 2.3 KB per person | 51 MB for 22,000 people (your performers plus external sources). |
| External sources | StashDB about 25 MB (growing to about 110 MB), FansDB about 11 MB | Only when turned on. |
| numpy | 65 MB | Installed into `<stash config>/stashnet/pylib/` on first run. |

- **GPU:** optional. Any GPU that Immich supports (NVIDIA, AMD, Intel) makes identification and the first update much faster; the CPU image works everywhere, just slower.
- **CPU:** ffmpeg decodes the frames of a clip in parallel (7 at once), so more cores help with video, especially 4K.
- **Memory:** Immich keeps the face model loaded. Measured on a desktop with a 16 GB AMD GPU, the Immich container used 7 GB of RAM and 4 GB of GPU memory, but it also runs other models there, so StashNet alone needs less.

---

## Understanding results

- **Score:** the similarity, from 0 to 1. Above about 0.40 is a strong match; between 0.25 and 0.35, check the suggestion.
- **Order:** best first, up to 3 people per face.
- **No suggestion:** nobody scored above the match threshold. The performer may not be in the database yet, or the faces were too small or turned away.
- **Wrong suggestion:** the right performer may have few faces in the gallery. Tag more scenes with them and update the face gallery; see [Face Learning](face-learning.md).

### Settings that change results

| Setting | Effect |
|---|---|
| Match threshold | Higher gives fewer, surer suggestions. |
| Fetch external sources | Adds StashDB and FansDB performers you don't have: female, male and other, each its own database. |
| Profile pictures only | Learns less, so suggestions are weaker; for libraries with unreliable tags. |
