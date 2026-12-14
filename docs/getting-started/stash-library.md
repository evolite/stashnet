# Your Stash library

StashNet doesn't make sprites, covers, previews or thumbnails. It reads the ones Stash has made. Where it reads your files instead, see [How each item is read](#how-each-item-is-read). On a NAS, that means reading over the network.

To make the missing ones, use Stash's **Tasks → Generate** (it skips existing ones). Tick the same options under **Scan** so new files get them:

| Generate | Used for | Without it |
|---|---|---|
| **Scrubber sprites** | Visual search reads each scene from its sprite tiles. | Much slower, and fewer moments found. The most important one. |
| **Scene covers** | Performers reads them as a scene's first frame. | Slower. |
| **Previews** (scenes and clips) | Performers reads its scene frames from them, instead of the video files. | The video file is read instead. |
| **Image thumbnails** | Visual search reads each image from its thumbnail. | Slower first update. |
| **Markers** (previews) | Visual search and duplicates read a marker's start from them. | Slower. |
| **Marker screenshots** | A marker's first picture, also used by Performers. | A marker of a scene without a video file can't be read. |

[Tools → StashNet](../tools/stashnet.md) shows how many are missing. Its **Generate missing** button runs the same Stash task for them. It appears under **Settings → Tasks**.

## How each item is read

| Item | Visual search | Performers | Text reading |
|---|---|---|---|
| Scene | Sprite tiles: 81, 27 (Fewer frames) or 9 (Quick); 3–12 frames of the file without a sprite | Cover, up to 4 marker screenshots, then frames of its preview (of the file with All, full size): 5 in all | 5 frames of the file (of its preview with Previews) |
| Marker | Screenshot, plus a frame every 4 seconds to its end (3–8) | Through its scene | – |
| Clip | A frame every 4 seconds of the file (3–8; at most 3 with Fewer frames, 2 with Quick) | 4 frames of its preview (of the file with All, full size) | 5 frames of the file |
| Still image | Thumbnail | Thumbnail (the file with All, full size) | The file (its thumbnail with Previews) |

Any file Stash can play works. A slow drive mostly slows the first update.
