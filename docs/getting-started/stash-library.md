# What StashNet needs from your library

StashNet reads the pictures Stash has already made where it can, and decodes video with ffmpeg only for the rest. Some of Stash's **Generate** options make a big difference; others aren't used at all.

## In short

Before the first **StashNet: Update search index** or **Update face gallery**, run **Tasks → Generate** with:

- **Scrubber sprites**
- **Scene covers**
- **Image thumbnails**
- **Markers**, with **Marker screenshots**, for libraries with markers

Tick the same options under **Scan** so new files get them as they're added.

The [StashNet page](../reference/troubleshooting.md#the-stashnet-page) shows how many of these your library still lacks, and can generate them.

## What each one is used for

| Stash option | Used by | Without it |
|---|---|---|
| **Scrubber sprites** | Visual search: a scene is read from the 81 tiles of its sprite, one about every 22 seconds of a 30-minute scene. | The most important one. Frames are decoded from each scene's video instead: much slower, and only 3 to 12 per scene (one a minute), so "more like this" and searches find fewer moments. |
| **Scene covers** | Face learning: the cover of a scene with performers is its first frame, read without decoding video. | One more frame is decoded from the video. Slower, same result. |
| **Image thumbnails** | Visual search: a still image is read from its thumbnail. | Stash makes each thumbnail when StashNet first asks for it, so the first update is slower. |
| **Markers** (the 20-second marker previews) | Visual search: a marker's first 20 seconds are read from its small preview video. Duplicates: a marker's opening is read from it. | Those frames are decoded from the scene's video instead. Slower, same result. |
| **Marker screenshots** | Visual search: the screenshot is a marker's first picture. Face learning also reads them as frames of scenes with performers. | The marker is read from its other frames. A marker whose scene has no video file can't be read at all. |
| Previews, animated image previews, image clip previews | Not used. | No difference. |
| Perceptual hashes (phash) | Not used. Duplicate clips makes its own fingerprints, because Stash's video phash doesn't tell short clips apart. | No difference. |

## How each item is read

| Item | Visual search | Face learning |
|---|---|---|
| Scene | Its 81 sprite tiles, or 3 to 12 decoded frames without a sprite. | 5 frames: its cover, up to 4 marker screenshots, and decoded frames for the rest. |
| Marker | Its screenshot, plus a frame about every 4 seconds from its start to its end (20 seconds when it has no end), 3 to 8 frames. | Through its scene. |
| Clip (a video Stash lists as an image) | A frame about every 4 seconds across the clip, 3 to 8 frames, decoded from the file. | 4 frames decoded from the file. |
| Still image | Its thumbnail. | The file itself. |

## Files

StashNet runs inside Stash and uses the paths Stash has, so any file Stash can play works. Files on a slow drive (USB, network share) mostly slow down the first update; later updates only read what's new or changed.
