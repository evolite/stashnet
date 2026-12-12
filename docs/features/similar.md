# Similar

Finds markers, images and scene moments that look like the one you're watching: the same pose, angle or setting, without words.

**Needs:** the [content index](content-indexing.md). The ML server only for the frame on screen.

**Try it:** [StashNet Playground](../tools/playground.md) → **Similar**. API: [`similar`](../developers/plugin-api.md#similar).

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - **Fill in missing tags.** For each untagged image, offer the tags its closest look-alikes share ([`similar`](../developers/plugin-api.md#similar)).
    - **Group loose images into sets.** Images that look alike, such as one photoshoot, become a gallery.
    - **Suggest tags for the frame on screen** from the tags of the items that look most like it. StashGifs does this.

    More ideas: [Endless Possibilities](../developers/ideas.md).

## How it works

1. **The starting picture** is the item's saved pictures: a marker, image or clip as a whole, a scene at its current moment. Or send the frame on screen.
2. **Every picture in the index is compared** with it.
3. **The closest come first,** leaving out the item and the rest of its scene.

[![Every still in the library is a dot, and alike pictures land close together, such as beach, pool or kitchen shots. The words "red dress on a beach" land as a dot among the beach stills, and the 5 nearest stills are the answer](../search-map.svg)](../search-map.svg){ target="_blank" title="Open full size" }
