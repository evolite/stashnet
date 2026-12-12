# Your Stash library

StashNet reads the pictures Stash has already made, and decodes video only for the rest. Generate these with **Tasks → Generate**, and tick them under **Scan** too, so new files get them:

| Generate | Used for | Without it |
|---|---|---|
| **Scrubber sprites** | Visual search reads each scene from its 81 sprite tiles. | Much slower, and fewer moments found. The most important one. |
| **Scene covers** | Face learning reads them as a scene's first frame. | Slower. |
| **Image thumbnails** | Visual search reads each image from its thumbnail. | Slower first update. |
| **Markers** (previews) | Visual search and duplicates read a marker's start from them. | Slower. |
| **Marker screenshots** | A marker's first picture, also used by face learning. | A marker of a scene without a video file can't be read. |

[The StashNet page](../using/stashnet-page.md) shows what's missing and generates it.

## How each item is read

| Item | Visual search | Face learning |
|---|---|---|
| Scene | 81 sprite tiles (or 3–12 frames without a sprite) | Cover, up to 4 marker screenshots, decoded frames: 5 in all |
| Marker | Screenshot, plus a frame every 4 seconds to its end (3–8) | Through its scene |
| Clip | A frame every 4 seconds (3–8) | 4 frames |
| Still image | Thumbnail | The file |

Any file Stash can play works. A slow drive mostly slows the first update.
