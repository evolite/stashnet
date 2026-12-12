# Similar

Finds markers, images and scene moments that look like the one you're watching: the same pose, angle or setting, without words.

**Needs:** the [content index](content-indexing.md). Immich ML only for the frame on screen.

**Try it:** [StashNet Playground](../tools/playground.md) → **Similar**. API: [`similar`](../developers/plugin-api.md#similar).

![How the search index is built and used. Build: every scene, marker, clip and image; about one still every 4 seconds; SigLIP turns each into a 768-d vector, saved as float16 in the search index; how new clips start is noted for duplicates. Search: words or a frame become the same kind of vector, are compared with every still, and each item is ranked by its best still, closest first](../search-flow.svg)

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
