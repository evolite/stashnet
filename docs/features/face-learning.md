# Face Learning

StashNet builds its face gallery from your own library: the profile pictures of your performers, and the scenes and images they're tagged in. Run **Tasks → StashNet: Update face gallery** to update it. It only reads what's new since the last run, and an update that stops halfway carries on next time.

![How a face is learned: a scene or image with performers added in Stash; large, clear faces in its frames; a face fits the tag when it looks like a tagged performer, clearly more than the others tagged, with no untagged look-alike; then it is learned, up to 16 per performer without near-copies](../learning.svg)

## Prerequisites

- Performers with profile pictures, or with scenes and images tagged with them.
- Immich ML running.
- Scene covers and marker screenshots generated in Stash make it faster. See [Your Stash library](../getting-started/stash-library.md).

---

## How it works

### 1. Profile pictures

Every performer's profile picture is read first. Its biggest clear face becomes the first face of that performer; small pictures are upscaled so their faces can be found.

### 2. Tagged scenes and images

Then StashNet reads up to 8 scenes and 12 images per performer that they're tagged in. A scene gives 5 frames: its cover and up to 4 marker screenshots, with frames decoded from the video for the rest. A clip gives 4 frames, a still image itself. A face in them is learned only when all of these hold:

- **It's large and clear:** at least 90 pixels high, with a detection score of at least 0.8.
- **It fits the tag:** it looks like the tagged performer, at least 0.25 when they're alone in the item and 0.30 with others.
- **It's not someone else:** it looks clearly more like this performer than like the others tagged on the item, and no known performer who isn't tagged looks clearly more like it. Untagged co-stars are never learned.
- **It's new:** not a near-copy of a face already learned.

Each performer keeps up to 16 faces.

### 3. Performers without a profile picture

A performer with no profile picture starts from their tagged items: when the same face appears in at least 3 frames where they're the only one tagged, that face becomes their first.

---

## Add faces yourself

- **Drop folder:** put photos in `<stash config>/stashnet/faces/<Performer name>/`. The next update adds them. A folder named after one of your performers (name or alias) adds to their faces; any other name becomes a new person StashNet can suggest.
- **External sources:** StashDB and FansDB performers you don't have. See [External Sources](external-sources.md).
- **Premade databases:** `.zip` links in the settings. See [Database Format](../developers/database-format.md).

---

## Tips

- Tag scenes with every performer in them. Faces are only learned from tagged items, and a missing tag makes StashNet skip the faces it can't place.
- Run **Update face gallery** again after tagging; it only reads new items.
- **Profile pictures only** in the settings turns step 2 off, for libraries whose tags aren't reliable.

---

## Auto-update

Set **Auto-update every N hours** (off by default) and StashNet runs **Update face gallery** every N hours, which also downloads new versions of the external sources.

Stash can't start plugins on a schedule. Instead, StashNet checks whether an update is due whenever a performer, scene or image is created or edited (scans included) and whenever a plugin calls `health`, which StashGifs does each time it opens. If you don't use Stash for a while, the update runs the next time you do.
