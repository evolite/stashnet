# Your Stash library

StashNet doesn't make sprites, covers, previews or thumbnails of its own: it reads the ones Stash has already made. Three things still read your video and image files, as the table at the bottom shows: **All scenes and images** under Faces, visual search for clips (fewer of them at a quicker level), and **Text reading** from your files (with **From Stash's previews**, only clips). On a NAS that means reading those files over the network.

To make the missing ones, use Stash's own **Tasks → Generate** (it skips the ones that exist), and tick them under **Scan** too, so new files get them:

| Generate | Used for | Without it |
|---|---|---|
| **Scrubber sprites** | Visual search reads each scene from its 81 sprite tiles. | Much slower, and fewer moments found. The most important one. |
| **Scene covers** | Face learning reads them as a scene's first frame. | Slower. |
| **Previews** (scenes and clips) | Face learning reads its scene frames from them, instead of the video files. | The video file is read instead. |
| **Image thumbnails** | Visual search reads each image from its thumbnail. | Slower first update. |
| **Markers** (previews) | Visual search and duplicates read a marker's start from them. | Slower. |
| **Marker screenshots** | A marker's first picture, also used by face learning. | A marker of a scene without a video file can't be read. |

[Tools → StashNet](../tools/stashnet.md) shows how many are missing. Its **Generate missing** button starts that same Stash task for them; it's a Stash job, listed under **Settings → Tasks**.

## How each item is read

| Item | Visual search | Face learning | Text reading |
|---|---|---|---|
| Scene | Sprite tiles: 81, 27 (Fewer frames) or 9 (Quick); 3–12 frames of the file without a sprite | Cover, up to 4 marker screenshots, then frames of its preview (of the file with All scenes and images): 5 in all | 5 frames of the file (of its preview with From Stash's previews) |
| Marker | Screenshot, plus a frame every 4 seconds to its end (3–8) | Through its scene | – |
| Clip | A frame every 4 seconds of the file (3–8; at most 3 with Fewer frames, 2 with Quick) | 4 frames of its preview (of the file with All scenes and images) | 5 frames of the file |
| Still image | Thumbnail | Thumbnail (the file with All scenes and images) | The file (its thumbnail with From Stash's previews) |

Any file Stash can play works. A slow drive mostly slows the first update.
