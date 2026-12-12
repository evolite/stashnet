# Performer Identification

StashNet looks at the faces in an image, a video frame or a whole scene, and suggests which performers they are. It compares each face with everyone in its people database: your performers, plus StashDB and FansDB performers if you've turned on [external sources](external-sources.md).

## Prerequisites

- Immich ML running and reachable. See [Installation (Linux)](../getting-started/installation-linux.md) or [Installation (Windows)](../getting-started/installation-windows.md) or [Installation (Mac)](../getting-started/installation-mac.md).
- A face gallery: run **Tasks → StashNet: Update face gallery** at least once.
- A plugin that asks StashNet, such as [StashGifs](https://github.com/evolite/stashgifs), through the [Plugin API](../developers/plugin-api.md). Try it in the [Playground](../using/playground.md) → **Identify**.

---

## How it works

1. **A plugin asks.** It sends the frame on screen, a scene or image, or both.
2. **Frames are read.** For a video, StashNet reads 8 frames (7 when the frame on screen is sent too). With a moment given (`at`, or `?t=` in a link), they're spread over the 12 seconds around it; otherwise over the whole scene, or the part being played (`start`/`end`).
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

## Speed and accuracy

- **Speed:** ffmpeg decodes the frames of a clip in parallel (7 at once) and they're sent to Immich ML together. On a GPU an identify takes about a third of a second, on 4 to 8 CPU cores a second or two; more cores help with 4K video. See [Performance](../reference/performance.md).
- **Accuracy:** with 8 frames at the default threshold, the right performer is suggested 83% of the time. See [Accuracy](../reference/accuracy.md).

---

## Understanding results

- **Score:** the similarity, from 0 to 1. Above about 0.40 is a strong match; between 0.25 and 0.35, check the suggestion.
- **Order:** best first, up to 3 people per face.
- **No suggestion:** nobody scored above the match threshold: the faces were small or turned away, or the person has no faces in the gallery.
- **Wrong suggestion:** the right performer may have few faces in the gallery. Add them to more scenes and update the face gallery; see [Face Learning](face-learning.md).

### Settings that change results

| Setting | Effect |
|---|---|
| Match threshold | Higher gives fewer, surer suggestions. |
| Fetch external sources | Adds StashDB and FansDB performers you don't have. |
| Profile pictures only | Learns less, so suggestions are weaker; for libraries where performers aren't reliably added. |
