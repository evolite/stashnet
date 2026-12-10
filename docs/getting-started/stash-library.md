# What StashNet needs from your library

StashNet reads the pictures Stash has already made, so it doesn't have to decode your videos itself. Some of Stash's **Generate** options make a big difference; others aren't used at all.

## In short

Before the first **StashNet: Update search index** or **Update face gallery**, run **Tasks → Generate** with:

- **Generate scrubber sprites**
- **Generate thumbnails for images**
- **Generate scene covers**
- **Marker screenshots**, for libraries with markers

Tick the same options under **Scan** so new files get them as they're added.

## What each one is used for

| Stash option | Used by | Without it |
|---|---|---|
| **Generate scrubber sprites** | Visual search: a scene is read from the 81 tiles of its sprite, one about every 22 seconds of a 30-minute scene. | The most important one. Each scene's video is decoded instead: much slower, and only 3 to 12 frames per scene, so "more like this" and searches find fewer moments. |
| **Generate thumbnails for images** | Visual search and duplicate clips: each image and clip is read from its thumbnail. | Stash makes each thumbnail when StashNet first asks for it, so the first update is slower. |
| **Generate scene covers** | Face learning: a tagged scene's cover is the first frame read, without decoding video. | The frames are decoded from the video instead. Slower, same result. |
| **Marker screenshots** | Visual search: a marker is its screenshot. Face learning also reads them for tagged scenes. | A marker without a screenshot can't be read. It's left out of the search index, and every update logs it as failed and tries again. |
| Generate previews, animated image previews, previews for image clips | Not used. | No difference. |
| Video and image perceptual hashes (phash) | Not used. Duplicate clips makes its own fingerprints, because Stash's video phash doesn't tell short clips apart. | No difference. |

## Files

StashNet runs inside Stash and reads video files with ffmpeg for face learning, scenes without a sprite and duplicate clips. It uses the paths Stash has, so any file Stash can play works. Files on a slow drive (USB, network share) mostly slow down the first update. Later updates only read what's new.

## A clip is one picture

Stash lists short clips as images, so the search index has one picture per clip: its thumbnail, a single frame. Searches and "more like this" judge a clip by that one frame. Scenes are judged by their sprite tiles across the whole video.
